package status

import (
	"encoding/json"
	"net/http"

	"github.com/dwilson/request-auth/pool"
)

type response struct {
	Pools []pool.PoolStatus `json:"pools"`
}

// Handler returns a http.HandlerFunc that serves live pool state as JSON.
func Handler(manager *pool.Manager) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(response{Pools: manager.AllStatuses()})
	}
}

// ResolvedHandler serves the limit every known domain runs under and where its delay comes from.
func ResolvedHandler(manager *pool.Manager) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		domains, err := manager.AllResolved()
		if err != nil {
			http.Error(w, "database: "+err.Error(), http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"domains": domains})
	}
}
