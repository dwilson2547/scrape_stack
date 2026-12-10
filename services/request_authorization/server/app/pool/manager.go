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

	// initDomain runs for at most one domain at a time per domain (a first request and a reload can both
	// ask for it); fetchRobots is robots.Fetch, swapped in tests.
	initMu      sync.Mutex
	initRunning map[string]bool
	fetchRobots func(domain string) (robots.Result, error)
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
		reloadInterval: reloadIntervalOf(cfg),
		initRunning:    make(map[string]bool),
		fetchRobots:    robots.Fetch,
	}
	go m.reloadLoop()
	return m, nil
}

// reloadIntervalOf is config_reload_interval_seconds, kept within 1 s..1 h (a ticker can't take 0).
func reloadIntervalOf(cfg db.GlobalConfig) time.Duration {
	s := cfg.ConfigReloadIntervalSeconds
	if s < 1 {
		s = 30
	}
	if s > 3600 {
		s = 3600
	}
	return time.Duration(s) * time.Second
}

// robotsDue says whether a live site's robots.txt should be fetched again: never fetched (no row), or its
// re-check time has passed or was cleared (the management API's "refresh" clears it). An overridden row is
// never re-fetched: a fetch doesn't overwrite it anyway.
func robotsDue(r *db.RobotsTxtRow, nowMs int64) bool {
	if r == nil {
		return true
	}
	if r.IsOverridden {
		return false
	}
	return !r.ExpiresAtUnixMs.Valid || r.ExpiresAtUnixMs.Value <= nowMs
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
	m.startInit(domain)
	return p
}

// startInit runs initDomain in the background unless it is already running for this domain.
func (m *Manager) startInit(domain string) {
	m.initMu.Lock()
	defer m.initMu.Unlock()
	if m.initRunning[domain] {
		return
	}
	m.initRunning[domain] = true
	go func() {
		defer func() {
			m.initMu.Lock()
			delete(m.initRunning, domain)
			m.initMu.Unlock()
		}()
		m.initDomain(domain)
	}()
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

// initDomain inserts the domain row (if missing) and fetches robots.txt. It runs on a domain's first
// request and again from reload when the row was removed or robots.txt is due (startInit).
func (m *Manager) initDomain(domain string) {
	if err := m.dbClient.UpsertDomain(domain); err != nil {
		log.Printf("upsert domain %s: %v", domain, err)
	}

	m.mu.RLock()
	ttlHours := m.globalConfig.RobotsTxtTTLHours
	retryHours := m.globalConfig.RobotsTxtRetryHours
	m.mu.RUnlock()

	result, err := m.fetchRobots(domain)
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
	interval := m.reloadInterval
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for range ticker.C {
		if err := m.reload(); err != nil {
			log.Printf("config reload: %v", err)
		}
		// a changed config_reload_interval_seconds applies from the next tick, not the next restart
		m.mu.RLock()
		next := reloadIntervalOf(m.globalConfig)
		m.mu.RUnlock()
		if next != interval {
			log.Printf("config reload interval %s -> %s", interval, next)
			interval = next
			ticker.Reset(interval)
		}
	}
}

// reload re-reads the global config and every domain's rows (one query) and applies them to the live
// pools. A database error leaves every pool on the limit it has. For a live site it also puts back a row
// that was removed while in use (otherwise the site would run on the defaults, ignoring robots.txt, until
// a restart) and re-fetches robots.txt when it is due (robotsDue): both through startInit.
func (m *Manager) reload() error {
	cfg, err := m.dbClient.GetGlobalConfig()
	if err != nil {
		return err
	}
	rows, err := m.dbClient.ListDomainLimitRows()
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

	byName := make(map[string]*db.DomainLimitRows, len(rows))
	for i := range rows {
		byName[rows[i].Domain.Name] = &rows[i]
	}
	now := time.Now().UnixMilli()
	for domain, p := range pools {
		r, ok := byName[domain]
		if !ok {
			p.UpdateConfig(Resolve(domain, cfg, nil, nil, nil).Config())
			m.startInit(domain)
			continue
		}
		p.UpdateConfig(Resolve(domain, cfg, &r.Domain, r.Bucket, r.Robots).Config())
		if robotsDue(r.Robots, now) {
			m.startInit(domain)
		}
	}
	return nil
}
