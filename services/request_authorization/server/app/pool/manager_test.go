package pool

import (
	"context"
	"database/sql"
	"os"
	"sync"
	"testing"
	"time"

	"github.com/dwilson/request-auth/db"
	"github.com/dwilson/request-auth/metrics"
	"github.com/dwilson/request-auth/robots"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

// Needs a throwaway Postgres: REQUEST_AUTH_TEST_DATABASE_URL=postgres://...?sslmode=disable (the schema is
// created on connect). Skipped without it.
func testManager(t *testing.T) *Manager {
	t.Helper()
	dsn := os.Getenv("REQUEST_AUTH_TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("REQUEST_AUTH_TEST_DATABASE_URL not set")
	}
	client, err := db.New(dsn)
	require.NoError(t, err)
	m, err := NewManager(client, metrics.NewNoop())
	require.NoError(t, err)
	return m
}

// The first permit for a domain the server has never seen resolves its config while holding the manager's
// write lock; resolve taking the read lock as well deadlocked here (2026-12-10, caught before prod).
func TestManager_FirstPermitForANewDomainIsGranted(t *testing.T) {
	m := testManager(t)
	domain := "first-permit-" + time.Now().Format("150405.000000") + ".invalid"
	type result struct {
		permitID string
		err      error
	}
	granted := make(chan result, 1)
	go func() { // a deadlock never returns, so wait on a channel rather than the call
		g, err := m.Acquire(context.Background(), "client-1", domain, 1)
		if err != nil {
			granted <- result{err: err}
			return
		}
		granted <- result{permitID: g.PermitId}
	}()
	select {
	case r := <-granted:
		require.NoError(t, r.err)
		assert.NotEmpty(t, r.permitID)
	case <-time.After(3 * time.Second):
		t.Fatal("no grant within 3 s: the manager is stuck")
	}

	// The domain row is inserted by initDomain in the background, so it reaches /resolved a moment later.
	assert.Eventually(t, func() bool {
		r, err := m.AllResolved()
		if err != nil {
			return false
		}
		for _, d := range r {
			if d.Domain == domain {
				return true
			}
		}
		return false
	}, 3*time.Second, 50*time.Millisecond, "the new domain reaches /resolved")
	require.NoError(t, m.reload(), "reload resolves every live pool again")
}

// /resolved reads every domain with one joined query; a pool reads its domain with two. Both must give the
// same answer for every source of a delay, or the UI explains a limit the server isn't applying.
func TestManager_AllResolvedMatchesThePoolPath(t *testing.T) {
	m := testManager(t)
	raw, err := sql.Open("postgres", os.Getenv("REQUEST_AUTH_TEST_DATABASE_URL"))
	require.NoError(t, err)
	defer raw.Close()
	sfx := time.Now().Format("150405.000000")
	exec := func(q string, args ...any) {
		t.Helper()
		_, err := raw.Exec(q, args...)
		require.NoError(t, err)
	}
	exec(`INSERT INTO buckets (name, pool_size, base_delay_ms) VALUES ($1, 8, 200)`, "cdn-"+sfx)
	names := map[string]string{
		"bucket": "in-bucket-" + sfx + ".invalid", "domain": "own-delay-" + sfx + ".invalid",
		"robots": "robots-" + sfx + ".invalid", "robots_override": "override-" + sfx + ".invalid",
		"default": "plain-" + sfx + ".invalid",
	}
	for _, n := range names {
		exec(`INSERT INTO domains (name) VALUES ($1)`, n)
	}
	exec(`UPDATE domains SET bucket_id = (SELECT id FROM buckets WHERE name = $1) WHERE name = $2`, "cdn-"+sfx, names["bucket"])
	exec(`UPDATE domains SET base_delay_ms = 2000, max_delay_ms = 90000 WHERE name = $1`, names["domain"])
	require.NoError(t, m.dbClient.UpsertRobotsTxtSuccess(names["robots"], 10000, 24))
	require.NoError(t, m.dbClient.UpsertRobotsTxtSuccess(names["robots_override"], 10000, 24))
	exec(`UPDATE robots_txt_cache SET is_overridden = '1', override_delay_ms = 3000, original_crawl_delay_ms = 10000 WHERE domain = $1`, names["robots_override"])
	require.NoError(t, m.dbClient.UpsertRobotsTxtSuccess(names["bucket"], 10000, 24)) // ignored inside a bucket

	all, err := m.AllResolved()
	require.NoError(t, err)
	byName := map[string]Resolved{}
	for _, r := range all {
		byName[r.Domain] = r
	}
	for source, name := range names {
		got, ok := byName[name]
		require.True(t, ok, name)
		assert.Equal(t, source, got.DelaySource, name)
		assert.Equal(t, m.resolve(m.globalConfig, name), got, "joined query and pool path agree for %s", name)
	}
	assert.Equal(t, int64(200), byName[names["bucket"]].BaseDelayMs)
	assert.Equal(t, 8, byName[names["bucket"]].PoolSize)
	assert.Equal(t, int64(3000), byName[names["robots_override"]].BaseDelayMs)
	assert.Equal(t, int64(10000), byName[names["robots"]].BaseDelayMs)
}

func TestRobotsDue(t *testing.T) {
	now := int64(1_000_000)
	at := func(ms int64) db.NullInt64 { return db.NullInt64{Value: ms, Valid: true} }
	assert.True(t, robotsDue(nil, now), "never fetched")
	assert.True(t, robotsDue(&db.RobotsTxtRow{}, now), "re-check time cleared (the API's refresh)")
	assert.True(t, robotsDue(&db.RobotsTxtRow{ExpiresAtUnixMs: at(now)}, now), "re-check time reached")
	assert.False(t, robotsDue(&db.RobotsTxtRow{ExpiresAtUnixMs: at(now + 1)}, now), "not yet")
	assert.False(t, robotsDue(&db.RobotsTxtRow{IsOverridden: true}, now), "overridden: a fetch wouldn't change it")
}

func TestReloadIntervalOf(t *testing.T) {
	assert.Equal(t, 30*time.Second, reloadIntervalOf(db.GlobalConfig{ConfigReloadIntervalSeconds: 30}))
	assert.Equal(t, 30*time.Second, reloadIntervalOf(db.GlobalConfig{}), "0 would panic the ticker")
	assert.Equal(t, time.Hour, reloadIntervalOf(db.GlobalConfig{ConfigReloadIntervalSeconds: 999999}))
}

// a live site whose robots.txt fetches are counted and answered from delayMs, with no network
func liveSite(t *testing.T, m *Manager, delayMs *int64, calls *int) (string, *sql.DB) {
	t.Helper()
	var mu sync.Mutex
	m.fetchRobots = func(string) (robots.Result, error) {
		mu.Lock()
		defer mu.Unlock()
		*calls++
		return robots.Result{Found: true, CrawlDelayMs: *delayMs}, nil
	}
	raw, err := sql.Open("postgres", os.Getenv("REQUEST_AUTH_TEST_DATABASE_URL"))
	require.NoError(t, err)
	t.Cleanup(func() { raw.Close() })
	domain := "live-" + time.Now().Format("150405.000000") + ".invalid"
	g, err := m.Acquire(context.Background(), "client-1", domain, 1)
	require.NoError(t, err)
	m.Return(g.PermitId, 200)
	m.waitInit(t, domain)
	return domain, raw
}

func (m *Manager) waitInit(t *testing.T, domain string) {
	t.Helper()
	require.Eventually(t, func() bool {
		m.initMu.Lock()
		defer m.initMu.Unlock()
		return !m.initRunning[domain]
	}, 3*time.Second, 10*time.Millisecond)
}

func robotsDelay(t *testing.T, raw *sql.DB, domain string) int64 {
	t.Helper()
	var v sql.NullInt64
	require.NoError(t, raw.QueryRow(`SELECT crawl_delay_ms FROM robots_txt_cache WHERE domain = $1`, domain).Scan(&v))
	return v.Int64
}

// The management API's "re-fetch" clears expires_at; before 2026-12-10 nothing read it, so robots.txt was
// only fetched on a site's first request after a server start.
func TestManager_ReloadRefetchesRobotsTxtWhenDue(t *testing.T) {
	m := testManager(t)
	delay, calls := int64(7000), 0
	domain, raw := liveSite(t, m, &delay, &calls)
	require.Equal(t, 1, calls)
	assert.Equal(t, int64(7000), robotsDelay(t, raw, domain))

	require.NoError(t, m.reload()) // re-check time in the future: no fetch
	m.waitInit(t, domain)
	assert.Equal(t, 1, calls)

	delay = 9000
	_, err := raw.Exec(`UPDATE robots_txt_cache SET expires_at = NULL WHERE domain = $1`, domain)
	require.NoError(t, err)
	require.NoError(t, m.reload())
	m.waitInit(t, domain)
	assert.Equal(t, 2, calls)
	assert.Equal(t, int64(9000), robotsDelay(t, raw, domain), "the new Crawl-delay is stored")
	require.NoError(t, m.reload())
	m.waitInit(t, domain)
	assert.Equal(t, int64(9000), m.resolve(m.globalConfig, domain).BaseDelayMs, "and the pool runs on it")

	_, err = raw.Exec(`UPDATE robots_txt_cache SET is_overridden = '1', override_delay_ms = 3000, expires_at = NULL WHERE domain = $1`, domain)
	require.NoError(t, err)
	require.NoError(t, m.reload())
	m.waitInit(t, domain)
	assert.Equal(t, 2, calls, "an overridden robots.txt is not fetched again")
}

// A site removed (DELETE /api/domains/<site>) while the server has a pool for it used to run on the
// defaults, ignoring robots.txt, with no row until a restart.
func TestManager_ReloadPutsBackALiveSiteThatWasRemoved(t *testing.T) {
	m := testManager(t)
	delay, calls := int64(7000), 0
	domain, raw := liveSite(t, m, &delay, &calls)
	_, err := raw.Exec(`DELETE FROM domains WHERE name = $1`, domain)
	require.NoError(t, err)

	require.NoError(t, m.reload())
	m.waitInit(t, domain)
	var n int
	require.NoError(t, raw.QueryRow(`SELECT count(*) FROM domains WHERE name = $1`, domain).Scan(&n))
	assert.Equal(t, 1, n, "the row is back")
	require.NoError(t, m.reload())
	assert.Equal(t, int64(7000), m.resolve(m.globalConfig, domain).BaseDelayMs, "robots.txt applies again")
}
