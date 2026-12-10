package db

import (
	"database/sql"
	_ "embed"
	"fmt"
	"strconv"
	"time"

	_ "github.com/lib/pq"
)

//go:embed schema.sql
var schemaSQL string

type Client struct {
	db *sql.DB
}

func New(dsn string) (*Client, error) {
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		return nil, err
	}
	if err := initSchema(db); err != nil {
		return nil, fmt.Errorf("schema init: %w", err)
	}
	return &Client{db: db}, nil
}

func initSchema(db *sql.DB) error {
	_, err := db.Exec(schemaSQL)
	return err
}

func (c *Client) GetGlobalConfig() (GlobalConfig, error) {
	rows, err := c.db.Query(`SELECT key, value FROM global_config`)
	if err != nil {
		return GlobalConfig{}, err
	}
	defer rows.Close()

	m := make(map[string]string)
	for rows.Next() {
		var k, v string
		if err := rows.Scan(&k, &v); err != nil {
			return GlobalConfig{}, err
		}
		m[k] = v
	}

	pi := func(key string, def int64) int64 {
		if v, ok := m[key]; ok {
			if n, err := strconv.ParseInt(v, 10, 64); err == nil {
				return n
			}
		}
		return def
	}
	pf := func(key string, def float64) float64 {
		if v, ok := m[key]; ok {
			if f, err := strconv.ParseFloat(v, 64); err == nil {
				return f
			}
		}
		return def
	}

	return GlobalConfig{
		DefaultPoolSize:             pi("default_pool_size", 1),
		DefaultBaseDelayMs:          pi("default_base_delay_ms", 5000),
		DefaultBackoffMultiplier:    pf("default_backoff_multiplier", 3.0),
		DefaultMaxDelayMs:           pi("default_max_delay_ms", 60000),
		DefaultRecoveryThreshold:    pi("default_recovery_threshold", 10),
		RobotsTxtTTLHours:           pi("robots_txt_ttl_hours", 24),
		RobotsTxtRetryHours:         pi("robots_txt_retry_hours", 24),
		ConfigReloadIntervalSeconds: pi("config_reload_interval_seconds", 30),
	}, nil
}

func (c *Client) GetDomainWithBucket(name string) (*DomainRow, *BucketRow, error) {
	row := c.db.QueryRow(`
		SELECT d.id, d.name,
		       d.bucket_id, d.pool_size, d.base_delay_ms, d.backoff_multiplier, d.max_delay_ms, d.recovery_threshold,
		       b.id, b.name, b.pool_size, b.base_delay_ms, b.backoff_multiplier, b.max_delay_ms, b.recovery_threshold
		FROM domains d
		LEFT JOIN buckets b ON d.bucket_id = b.id
		WHERE d.name = $1`, name)

	var d DomainRow
	var bID, bPoolSize, bBaseDelay, bMaxDelay, bRecovery sql.NullInt64
	var bName sql.NullString
	var bMultiplier sql.NullFloat64
	var dBucketID, dPoolSize, dBaseDelay, dMaxDelay, dRecovery sql.NullInt64
	var dMultiplier sql.NullFloat64

	err := row.Scan(
		&d.ID, &d.Name,
		&dBucketID, &dPoolSize, &dBaseDelay, &dMultiplier, &dMaxDelay, &dRecovery,
		&bID, &bName, &bPoolSize, &bBaseDelay, &bMultiplier, &bMaxDelay, &bRecovery,
	)
	if err == sql.ErrNoRows {
		return nil, nil, nil
	}
	if err != nil {
		return nil, nil, err
	}

	d.BucketID = NullInt64{Value: dBucketID.Int64, Valid: dBucketID.Valid}
	d.PoolSize = NullInt64{Value: dPoolSize.Int64, Valid: dPoolSize.Valid}
	d.BaseDelayMs = NullInt64{Value: dBaseDelay.Int64, Valid: dBaseDelay.Valid}
	d.BackoffMultiplier = NullFloat64{Value: dMultiplier.Float64, Valid: dMultiplier.Valid}
	d.MaxDelayMs = NullInt64{Value: dMaxDelay.Int64, Valid: dMaxDelay.Valid}
	d.RecoveryThreshold = NullInt64{Value: dRecovery.Int64, Valid: dRecovery.Valid}

	if !bID.Valid {
		return &d, nil, nil
	}
	bucket := &BucketRow{
		ID:                bID.Int64,
		Name:              bName.String,
		PoolSize:          NullInt64{Value: bPoolSize.Int64, Valid: bPoolSize.Valid},
		BaseDelayMs:       NullInt64{Value: bBaseDelay.Int64, Valid: bBaseDelay.Valid},
		BackoffMultiplier: NullFloat64{Value: bMultiplier.Float64, Valid: bMultiplier.Valid},
		MaxDelayMs:        NullInt64{Value: bMaxDelay.Int64, Valid: bMaxDelay.Valid},
		RecoveryThreshold: NullInt64{Value: bRecovery.Int64, Valid: bRecovery.Valid},
	}
	return &d, bucket, nil
}

// DomainLimitRows is one domain's rows as the limit resolution reads them: the domain, its bucket (nil when
// it has none) and its robots.txt cache row (nil when not fetched yet).
type DomainLimitRows struct {
	Domain DomainRow
	Bucket *BucketRow
	Robots *RobotsTxtRow
}

// ListDomainLimitRows returns every domain with its bucket and robots.txt rows, sorted by name, in one query
// (the status endpoint resolves them all on each request).
func (c *Client) ListDomainLimitRows() ([]DomainLimitRows, error) {
	rows, err := c.db.Query(`
		SELECT d.id, d.name,
		       d.bucket_id, d.pool_size, d.base_delay_ms, d.backoff_multiplier, d.max_delay_ms, d.recovery_threshold,
		       b.id, b.name, b.pool_size, b.base_delay_ms, b.backoff_multiplier, b.max_delay_ms, b.recovery_threshold,
		       r.domain, r.crawl_delay_ms,
		       EXTRACT(EPOCH FROM r.expires_at)::BIGINT * 1000,
		       EXTRACT(EPOCH FROM r.checked_at)::BIGINT * 1000,
		       r.is_overridden::int, r.override_delay_ms, r.original_crawl_delay_ms
		FROM domains d
		LEFT JOIN buckets b ON d.bucket_id = b.id
		LEFT JOIN robots_txt_cache r ON r.domain = d.name
		ORDER BY d.name`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ni := func(v sql.NullInt64) NullInt64 { return NullInt64{Value: v.Int64, Valid: v.Valid} }
	nf := func(v sql.NullFloat64) NullFloat64 { return NullFloat64{Value: v.Float64, Valid: v.Valid} }
	var out []DomainLimitRows
	for rows.Next() {
		var d DomainRow
		var dBucketID, dPoolSize, dBaseDelay, dMaxDelay, dRecovery sql.NullInt64
		var dMultiplier sql.NullFloat64
		var bID, bPoolSize, bBaseDelay, bMaxDelay, bRecovery sql.NullInt64
		var bName sql.NullString
		var bMultiplier sql.NullFloat64
		var rDomain sql.NullString
		var rCrawl, rExpires, rChecked, rOverridden, rOverride, rOrig sql.NullInt64
		if err := rows.Scan(
			&d.ID, &d.Name,
			&dBucketID, &dPoolSize, &dBaseDelay, &dMultiplier, &dMaxDelay, &dRecovery,
			&bID, &bName, &bPoolSize, &bBaseDelay, &bMultiplier, &bMaxDelay, &bRecovery,
			&rDomain, &rCrawl, &rExpires, &rChecked, &rOverridden, &rOverride, &rOrig,
		); err != nil {
			return nil, err
		}
		d.BucketID, d.PoolSize, d.BaseDelayMs = ni(dBucketID), ni(dPoolSize), ni(dBaseDelay)
		d.BackoffMultiplier, d.MaxDelayMs, d.RecoveryThreshold = nf(dMultiplier), ni(dMaxDelay), ni(dRecovery)
		row := DomainLimitRows{Domain: d}
		if bID.Valid {
			row.Bucket = &BucketRow{
				ID: bID.Int64, Name: bName.String,
				PoolSize: ni(bPoolSize), BaseDelayMs: ni(bBaseDelay), BackoffMultiplier: nf(bMultiplier),
				MaxDelayMs: ni(bMaxDelay), RecoveryThreshold: ni(bRecovery),
			}
		}
		if rDomain.Valid {
			row.Robots = &RobotsTxtRow{
				Domain: rDomain.String, CrawlDelayMs: ni(rCrawl), ExpiresAtUnixMs: ni(rExpires),
				CheckedAtUnixMs: ni(rChecked), IsOverridden: rOverridden.Valid && rOverridden.Int64 != 0,
				OverrideDelayMs: ni(rOverride), OrigCrawlDelayMs: ni(rOrig),
			}
		}
		out = append(out, row)
	}
	return out, rows.Err()
}

func (c *Client) UpsertDomain(name string) error {
	_, err := c.db.Exec(`INSERT INTO domains (name) VALUES ($1) ON CONFLICT DO NOTHING`, name)
	return err
}

// robots_txt_cache.is_overridden is INTEGER where this server created the table (schema.sql) and BOOLEAN NOT
// NULL with no default where the management API's create_all did. Every query reads and compares it as
// is_overridden::int and inserts it as the untyped '0', which work on both; a bare "= 0" and an insert that
// left it to the default both failed on the API's table, so no robots.txt was ever stored there.
func (c *Client) GetRobotsTxt(domain string) (*RobotsTxtRow, error) {
	row := c.db.QueryRow(`
		SELECT domain, crawl_delay_ms,
		       EXTRACT(EPOCH FROM expires_at)::BIGINT * 1000,
		       EXTRACT(EPOCH FROM checked_at)::BIGINT * 1000,
		       is_overridden::int, override_delay_ms, original_crawl_delay_ms
		FROM robots_txt_cache WHERE domain = $1`, domain)

	var r RobotsTxtRow
	var crawlDelay, expiresMs, checkedMs, overrideMs, origMs sql.NullInt64
	var isOverridden int

	err := row.Scan(&r.Domain, &crawlDelay, &expiresMs, &checkedMs,
		&isOverridden, &overrideMs, &origMs)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}

	r.CrawlDelayMs = NullInt64{Value: crawlDelay.Int64, Valid: crawlDelay.Valid}
	r.ExpiresAtUnixMs = NullInt64{Value: expiresMs.Int64, Valid: expiresMs.Valid}
	r.CheckedAtUnixMs = NullInt64{Value: checkedMs.Int64, Valid: checkedMs.Valid}
	r.IsOverridden = isOverridden != 0
	r.OverrideDelayMs = NullInt64{Value: overrideMs.Int64, Valid: overrideMs.Valid}
	r.OrigCrawlDelayMs = NullInt64{Value: origMs.Int64, Valid: origMs.Valid}
	return &r, nil
}

func (c *Client) UpsertRobotsTxtSuccess(domain string, crawlDelayMs int64, ttlHours int64) error {
	expiresAt := time.Now().UTC().Add(time.Duration(ttlHours) * time.Hour)
	_, err := c.db.Exec(`
		INSERT INTO robots_txt_cache (domain, crawl_delay_ms, fetched_at, expires_at, checked_at, is_overridden)
		VALUES ($1, $2, NOW(), $3, NOW(), '0')
		ON CONFLICT (domain) DO UPDATE SET
			crawl_delay_ms = excluded.crawl_delay_ms,
			fetched_at     = excluded.fetched_at,
			expires_at     = excluded.expires_at,
			checked_at     = excluded.checked_at,
			updated_at     = NOW()
		WHERE robots_txt_cache.is_overridden::int = 0`,
		domain, crawlDelayMs, expiresAt)
	return err
}

func (c *Client) UpsertRobotsTxtNotFound(domain string, retryHours int64) error {
	expiresAt := time.Now().UTC().Add(time.Duration(retryHours) * time.Hour)
	_, err := c.db.Exec(`
		INSERT INTO robots_txt_cache (domain, checked_at, expires_at, is_overridden)
		VALUES ($1, NOW(), $2, '0')
		ON CONFLICT (domain) DO UPDATE SET
			checked_at = NOW(),
			expires_at = $3,
			updated_at = NOW()`,
		domain, expiresAt, expiresAt)
	return err
}
