package pool

import (
	"testing"

	"github.com/dwilson/request-auth/db"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

var testGlobal = db.GlobalConfig{
	DefaultPoolSize:          1,
	DefaultBaseDelayMs:       5000,
	DefaultBackoffMultiplier: 3.0,
	DefaultMaxDelayMs:        60000,
	DefaultRecoveryThreshold: 10,
}

func set(v int64) db.NullInt64 { return db.NullInt64{Value: v, Valid: true} }

func robotsAsking(ms int64) *db.RobotsTxtRow {
	return &db.RobotsTxtRow{Domain: "x", CrawlDelayMs: set(ms)}
}

func TestResolve_UnknownDomainGetsDefaults(t *testing.T) {
	r := Resolve("x", testGlobal, nil, nil, robotsAsking(600000))
	assert.Equal(t, int64(5000), r.BaseDelayMs)
	assert.Equal(t, SourceDefault, r.DelaySource)
	require.NotNil(t, r.RobotsDelayMs) // still reported: it is what the site asks for
	assert.Equal(t, int64(600000), *r.RobotsDelayMs)
}

func TestResolve_RobotsCrawlDelaySetsTheDelay(t *testing.T) {
	r := Resolve("x", testGlobal, &db.DomainRow{Name: "x"}, nil, robotsAsking(10000))
	assert.Equal(t, int64(10000), r.BaseDelayMs)
	assert.Equal(t, SourceRobots, r.DelaySource)
}

func TestResolve_RobotsWithoutCrawlDelayFallsBackToDefault(t *testing.T) {
	r := Resolve("x", testGlobal, &db.DomainRow{Name: "x"}, nil, robotsAsking(0))
	assert.Equal(t, int64(5000), r.BaseDelayMs)
	assert.Equal(t, SourceDefault, r.DelaySource)
	assert.Nil(t, r.RobotsDelayMs)
}

func TestResolve_DomainDelayBeatsRobots(t *testing.T) {
	dom := &db.DomainRow{Name: "x", BaseDelayMs: set(2000)}
	r := Resolve("x", testGlobal, dom, nil, robotsAsking(10000))
	assert.Equal(t, int64(2000), r.BaseDelayMs)
	assert.Equal(t, SourceDomain, r.DelaySource)
	assert.Equal(t, int64(10000), *r.RobotsDelayMs) // what robots asks stays visible
}

func TestResolve_RobotsOverrideReplacesCrawlDelay(t *testing.T) {
	robots := &db.RobotsTxtRow{Domain: "x", CrawlDelayMs: set(600000), IsOverridden: true, OverrideDelayMs: set(3000)}
	r := Resolve("x", testGlobal, &db.DomainRow{Name: "x"}, nil, robots)
	assert.Equal(t, int64(3000), r.BaseDelayMs)
	assert.Equal(t, SourceRobotsOverride, r.DelaySource)
	assert.Equal(t, int64(3000), *r.RobotsOverrideMs)
	assert.Equal(t, int64(600000), *r.RobotsDelayMs)
}

func TestResolve_BucketDelayAndRobotsIgnoredInsideABucket(t *testing.T) {
	dom := &db.DomainRow{Name: "x", BucketID: set(1)}
	bucket := &db.BucketRow{ID: 1, Name: "cdn", PoolSize: set(8), BaseDelayMs: set(200)}
	r := Resolve("x", testGlobal, dom, bucket, robotsAsking(10000))
	assert.Equal(t, int64(200), r.BaseDelayMs)
	assert.Equal(t, 8, r.PoolSize)
	assert.Equal(t, SourceBucket, r.DelaySource)
	assert.Equal(t, "cdn", r.Bucket)
}

func TestResolve_BucketWithoutDelayGivesTheDefaultNotRobots(t *testing.T) {
	dom := &db.DomainRow{Name: "x", BucketID: set(1)}
	bucket := &db.BucketRow{ID: 1, Name: "cdn", PoolSize: set(8)}
	r := Resolve("x", testGlobal, dom, bucket, robotsAsking(10000))
	assert.Equal(t, int64(5000), r.BaseDelayMs)
	assert.Equal(t, SourceDefault, r.DelaySource)
	assert.Equal(t, "cdn", r.Bucket)
}

func TestResolve_DomainFieldsBeatBucketFields(t *testing.T) {
	dom := &db.DomainRow{Name: "x", BucketID: set(1), PoolSize: set(2), MaxDelayMs: set(120000),
		BackoffMultiplier: db.NullFloat64{Value: 2, Valid: true}, RecoveryThreshold: set(3)}
	bucket := &db.BucketRow{ID: 1, Name: "cdn", PoolSize: set(8), MaxDelayMs: set(1000), RecoveryThreshold: set(50)}
	r := Resolve("x", testGlobal, dom, bucket, nil)
	assert.Equal(t, 2, r.PoolSize)
	assert.Equal(t, int64(120000), r.MaxDelayMs)
	assert.Equal(t, 2.0, r.BackoffMultiplier)
	assert.Equal(t, 3, r.RecoveryThreshold)
	assert.Equal(t, r.Config(), Config{PoolSize: 2, BaseDelayMs: 5000, BackoffMultiplier: 2, MaxDelayMs: 120000, RecoveryThreshold: 3})
}
