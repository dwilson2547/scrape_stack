package pool

import "github.com/dwilson/request-auth/db"

// Where a domain's base delay comes from, highest priority first.
const (
	SourceDomain         = "domain"          // the domain's own base_delay_ms
	SourceRobotsOverride = "robots_override" // a robots.txt override (only outside a bucket)
	SourceRobots         = "robots"          // the site's robots.txt Crawl-delay (only outside a bucket)
	SourceBucket         = "bucket"          // the domain's bucket
	SourceDefault        = "default"         // global default_base_delay_ms
)

// Resolved is the limit a domain runs under and where its delay comes from: the pool's Config plus what
// the management UI needs to explain it. Served at /resolved; resolveConfig uses the same function, so
// the report and the running pools cannot disagree.
type Resolved struct {
	Domain            string  `json:"domain"`
	PoolSize          int     `json:"pool_size"`
	BaseDelayMs       int64   `json:"base_delay_ms"`
	BackoffMultiplier float64 `json:"backoff_multiplier"`
	MaxDelayMs        int64   `json:"max_delay_ms"`
	RecoveryThreshold int     `json:"recovery_threshold"`
	DelaySource       string  `json:"delay_source"`
	Bucket            string  `json:"bucket,omitempty"`
	// RobotsDelayMs is the Crawl-delay the site's robots.txt asks for (nil: none, or not fetched yet),
	// reported even when something else sets the delay.
	RobotsDelayMs *int64 `json:"robots_delay_ms"`
	// RobotsOverrideMs is a robots.txt override's delay (nil: no override).
	RobotsOverrideMs *int64 `json:"robots_override_ms"`
}

func (r Resolved) Config() Config {
	return Config{
		PoolSize:          r.PoolSize,
		BaseDelayMs:       r.BaseDelayMs,
		BackoffMultiplier: r.BackoffMultiplier,
		MaxDelayMs:        r.MaxDelayMs,
		RecoveryThreshold: r.RecoveryThreshold,
	}
}

// Resolve applies the priority chain: domain setting → robots.txt (override, else Crawl-delay; only for a
// domain with no delay of its own and no bucket) → bucket → global default. dom nil (a domain not in the
// database yet) gets the defaults. A robots.txt without a Crawl-delay is stored as 0, which falls back
// rather than meaning "no delay".
func Resolve(domain string, global db.GlobalConfig, dom *db.DomainRow, bucket *db.BucketRow, robots *db.RobotsTxtRow) Resolved {
	r := Resolved{
		Domain:            domain,
		PoolSize:          int(global.DefaultPoolSize),
		BaseDelayMs:       global.DefaultBaseDelayMs,
		BackoffMultiplier: global.DefaultBackoffMultiplier,
		MaxDelayMs:        global.DefaultMaxDelayMs,
		RecoveryThreshold: int(global.DefaultRecoveryThreshold),
		DelaySource:       SourceDefault,
	}
	if robots != nil {
		if robots.CrawlDelayMs.Valid && robots.CrawlDelayMs.Value > 0 {
			v := robots.CrawlDelayMs.Value
			r.RobotsDelayMs = &v
		}
		if robots.IsOverridden && robots.OverrideDelayMs.Valid {
			v := robots.OverrideDelayMs.Value
			r.RobotsOverrideMs = &v
		}
	}
	if dom == nil {
		return r
	}

	if bucket != nil {
		r.Bucket = bucket.Name
		if bucket.PoolSize.Valid {
			r.PoolSize = int(bucket.PoolSize.Value)
		}
		if bucket.BaseDelayMs.Valid {
			r.BaseDelayMs = bucket.BaseDelayMs.Value
			r.DelaySource = SourceBucket
		}
		if bucket.BackoffMultiplier.Valid {
			r.BackoffMultiplier = bucket.BackoffMultiplier.Value
		}
		if bucket.MaxDelayMs.Valid {
			r.MaxDelayMs = bucket.MaxDelayMs.Value
		}
		if bucket.RecoveryThreshold.Valid {
			r.RecoveryThreshold = int(bucket.RecoveryThreshold.Value)
		}
	}

	if !dom.BaseDelayMs.Valid && !dom.BucketID.Valid && robots != nil {
		if robots.IsOverridden && robots.OverrideDelayMs.Valid {
			r.BaseDelayMs = robots.OverrideDelayMs.Value
			r.DelaySource = SourceRobotsOverride
		} else if !robots.IsOverridden && robots.CrawlDelayMs.Valid && robots.CrawlDelayMs.Value > 0 {
			r.BaseDelayMs = robots.CrawlDelayMs.Value
			r.DelaySource = SourceRobots
		}
	}

	if dom.PoolSize.Valid {
		r.PoolSize = int(dom.PoolSize.Value)
	}
	if dom.BaseDelayMs.Valid {
		r.BaseDelayMs = dom.BaseDelayMs.Value
		r.DelaySource = SourceDomain
	}
	if dom.BackoffMultiplier.Valid {
		r.BackoffMultiplier = dom.BackoffMultiplier.Value
	}
	if dom.MaxDelayMs.Valid {
		r.MaxDelayMs = dom.MaxDelayMs.Value
	}
	if dom.RecoveryThreshold.Valid {
		r.RecoveryThreshold = int(dom.RecoveryThreshold.Value)
	}
	return r
}
