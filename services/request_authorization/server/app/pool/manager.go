package pool

import (
	"context"
	"log"
	"sort"
	"sync"
	"time"

	"go.opentelemetry.io/otel/metric"

	"github.com/dwilson/request-auth/db"
	"github.com/dwilson/request-auth/metrics"
	pb "github.com/dwilson/request-auth/proto"
	"github.com/dwilson/request-auth/robots"
)

// Manager owns all per-domain pools and handles config reload.
type Manager struct {
	mu             sync.RWMutex
	pools          map[string]*Pool
	dbClient       *db.Client
	inst           *metrics.Instruments
	globalConfig   db.GlobalConfig
	reloadInterval time.Duration
}

func NewManager(dbClient *db.Client, inst *metrics.Instruments) (*Manager, error) {
	cfg, err := dbClient.GetGlobalConfig()
	if err != nil {
		return nil, err
	}
	m := &Manager{
		pools:          make(map[string]*Pool),
		dbClient:       dbClient,
		inst:           inst,
		globalConfig:   cfg,
		reloadInterval: time.Duration(cfg.ConfigReloadIntervalSeconds) * time.Second,
	}
	go m.reloadLoop()
	return m, nil
}

func (m *Manager) Acquire(ctx context.Context, clientID, domain string, reqID int64) (*pb.PermitGrant, error) {
	return m.getOrCreate(domain).Acquire(ctx, clientID, reqID)
}

// Return releases the permit and returns the domain it belonged to (empty if not found)
// and how long the permit was held.
func (m *Manager) Return(permitID string, statusCode int32) (string, time.Duration) {
	m.mu.RLock()
	defer m.mu.RUnlock()
	for domain, p := range m.pools {
		if p.HasPermit(permitID) {
			holdDuration := p.Return(permitID, statusCode)
			return domain, holdDuration
		}
	}
	return "", 0
}

func (m *Manager) DisconnectClient(clientID string) {
	m.mu.RLock()
	defer m.mu.RUnlock()
	for _, p := range m.pools {
		p.DisconnectClient(clientID)
	}
}

func (m *Manager) AllStatuses() []PoolStatus {
	m.mu.RLock()
	defer m.mu.RUnlock()
	out := make([]PoolStatus, 0, len(m.pools))
	for _, p := range m.pools {
		out = append(out, p.Status())
	}
	// Map iteration order is random; sort so the dashboard doesn't reshuffle every poll.
	sort.Slice(out, func(i, j int) bool { return out[i].Domain < out[j].Domain })
	return out
}

func (m *Manager) getOrCreate(domain string) *Pool {
	m.mu.RLock()
	if p, ok := m.pools[domain]; ok {
		m.mu.RUnlock()
		return p
	}
	m.mu.RUnlock()

	m.mu.Lock()
	defer m.mu.Unlock()
	if p, ok := m.pools[domain]; ok {
		return p
	}

	cfg := m.resolve(m.globalConfig, domain).Config() // m.mu held for writing
	p := NewPool(domain, cfg)
	m.pools[domain] = p
	go m.initDomain(domain)
	return p
}

// resolve reads the domain's rows and applies Resolve with the given global config, for a pool. It takes no
// lock: getOrCreate calls it while holding m.mu for writing (sync.RWMutex is not reentrant, so taking the
// read lock here deadlocked the first permit request for every new domain), and each caller passes the
// global config it read under its own lock. As before: a domain not in the database yet (every first
// request: initDomain inserts it afterwards) or a database error gives the defaults without reading
// robots.txt, which only applies to a known domain, and a robots.txt read error is ignored.
func (m *Manager) resolve(global db.GlobalConfig, domain string) Resolved {
	domRow, bucketRow, err := m.dbClient.GetDomainWithBucket(domain)
	if err != nil || domRow == nil {
		return Resolve(domain, global, nil, nil, nil)
	}
	robots, err := m.dbClient.GetRobotsTxt(domain)
	if err != nil {
		robots = nil
	}
	return Resolve(domain, global, domRow, bucketRow, robots)
}

// AllResolved reports the limit every domain in the database runs under (or would, once requested), sorted
// by domain: the management UI's view of the configuration, including domains with no live pool. Unlike a
// pool, it fails on a database error rather than report the defaults as a domain's limit.
func (m *Manager) AllResolved() ([]Resolved, error) {
	rows, err := m.dbClient.ListDomainLimitRows()
	if err != nil {
		return nil, err
	}
	m.mu.RLock()
	global := m.globalConfig
	m.mu.RUnlock()
	out := make([]Resolved, 0, len(rows))
	for i := range rows {
		r := &rows[i]
		out = append(out, Resolve(r.Domain.Name, global, &r.Domain, r.Bucket, r.Robots))
	}
	return out, nil
}

// initDomain inserts the domain row and performs an async robots.txt fetch.
func (m *Manager) initDomain(domain string) {
	if err := m.dbClient.UpsertDomain(domain); err != nil {
		log.Printf("upsert domain %s: %v", domain, err)
	}

	m.mu.RLock()
	ttlHours := m.globalConfig.RobotsTxtTTLHours
	retryHours := m.globalConfig.RobotsTxtRetryHours
	m.mu.RUnlock()

	result, err := robots.Fetch(domain)
	if err != nil {
		log.Printf("robots.txt fetch %s: %v", domain, err)
		_ = m.dbClient.UpsertRobotsTxtNotFound(domain, retryHours)
		m.inst.RobotsFetchTotal.Add(context.Background(), 1,
			metric.WithAttributes(metrics.ResultAttr("error")))
		return
	}
	if !result.Found {
		_ = m.dbClient.UpsertRobotsTxtNotFound(domain, retryHours)
		m.inst.RobotsFetchTotal.Add(context.Background(), 1,
			metric.WithAttributes(metrics.ResultAttr("not_found")))
		return
	}
	if err := m.dbClient.UpsertRobotsTxtSuccess(domain, result.CrawlDelayMs, ttlHours); err != nil {
		log.Printf("upsert robots.txt %s: %v", domain, err)
	}
	m.inst.RobotsFetchTotal.Add(context.Background(), 1,
		metric.WithAttributes(metrics.ResultAttr("success")))
}

func (m *Manager) reloadLoop() {
	ticker := time.NewTicker(m.reloadInterval)
	defer ticker.Stop()
	for range ticker.C {
		if err := m.reload(); err != nil {
			log.Printf("config reload: %v", err)
		}
	}
}

func (m *Manager) reload() error {
	cfg, err := m.dbClient.GetGlobalConfig()
	if err != nil {
		return err
	}
	m.mu.Lock()
	m.globalConfig = cfg
	pools := make(map[string]*Pool, len(m.pools))
	for k, v := range m.pools {
		pools[k] = v
	}
	m.mu.Unlock()

	for domain, p := range pools {
		p.UpdateConfig(m.resolve(cfg, domain).Config())
	}
	return nil
}
