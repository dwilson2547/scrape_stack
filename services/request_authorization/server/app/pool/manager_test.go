package pool

import (
	"context"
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
