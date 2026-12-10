package pool

import (
	"context"
	"database/sql"
	"os"
	"testing"
	"time"

	"github.com/dwilson/request-auth/db"
	"github.com/dwilson/request-auth/metrics"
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
	exec(`UPDATE robots_txt_cache SET is_overridden = 1, override_delay_ms = 3000, original_crawl_delay_ms = 10000 WHERE domain = $1`, names["robots_override"])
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
