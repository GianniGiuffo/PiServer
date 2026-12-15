// Package pairdroplimit limits failed logins by TCP peer, separately for
// PairDrop (Caddy Basic auth) and Jellyfin (upstream login responses).
package pairdroplimit

import (
	"encoding/json"
	"errors"
	"math"
	"net"
	"net/http"
	"strconv"
	"sync"
	"time"

	"github.com/caddyserver/caddy/v2"
	"github.com/caddyserver/caddy/v2/caddyconfig/httpcaddyfile"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
)

func init() {
	caddy.RegisterModule(&Limit{})
	httpcaddyfile.RegisterHandlerDirective("pairdrop_limit", func(h httpcaddyfile.Helper) (caddyhttp.MiddlewareHandler, error) {
		sub, err := httpcaddyfile.ParseSegmentAsSubroute(h)
		if err != nil {
			return nil, err
		}
		return &Limit{Auth: sub.(*caddyhttp.Subroute)}, nil
	})
}

type Limit struct {
	Auth *caddyhttp.Subroute
	attempts
}

type attempts struct {
	mu      sync.Mutex
	clients map[string]*client
	sweep   time.Time
}

func (*Limit) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{ID: "http.handlers.pairdrop_limit", New: func() caddy.Module { return &Limit{} }}
}

func (l *Limit) Provision(ctx caddy.Context) error {
	// Never let an empty block or a conditional auth route grant access.
	var cfg struct{ Handler string }
	if l.Auth == nil || len(l.Auth.Routes) != 1 || len(l.Auth.Routes[0].MatcherSetsRaw) != 0 ||
		len(l.Auth.Routes[0].HandlersRaw) != 1 || json.Unmarshal(l.Auth.Routes[0].HandlersRaw[0], &cfg) != nil ||
		cfg.Handler != "authentication" {
		return errors.New("pairdrop_limit requires one unconditional basic_auth")
	}
	l.clients = make(map[string]*client)
	return l.Auth.Provision(ctx)
}

const window = time.Minute
const threshold = 5
const capacity = 16384

type client struct {
	auth     sync.Mutex
	users    int
	expires  time.Time
	failures []time.Time
}

func (l *attempts) acquire(ip string, now time.Time) *client {
	l.mu.Lock()
	defer l.mu.Unlock()
	if !now.Before(l.sweep) {
		for key, c := range l.clients {
			if c.users == 0 && !now.Before(c.expires) {
				delete(l.clients, key)
			}
		}
		l.sweep = now.Add(window)
	}
	c := l.clients[ip]
	if c == nil {
		if len(l.clients) >= capacity {
			return nil
		}
		c = &client{}
		l.clients[ip] = c
	}
	c.users++
	return c
}

func (l *attempts) release(ip string, c *client) {
	l.mu.Lock()
	defer l.mu.Unlock()
	c.users--
	if c.users == 0 && len(c.failures) == 0 {
		delete(l.clients, ip)
	}
}

func (c *client) retry(now time.Time) time.Duration {
	if len(c.failures) == threshold && now.Before(c.expires) {
		return c.expires.Sub(now)
	}
	for len(c.failures) > 0 && !now.Before(c.failures[0].Add(window)) {
		c.failures = c.failures[1:]
	}
	return 0
}

func (c *client) failed(now time.Time) {
	// Older attempts can expire while the upstream checks credentials.
	c.retry(now)
	c.failures = append(c.failures, now)
	c.expires = now.Add(window)
}

func (l *Limit) ServeHTTP(w http.ResponseWriter, r *http.Request, next caddyhttp.Handler) error {
	if r.Header.Get("Authorization") == "" {
		return l.Auth.ServeHTTP(w, r, next)
	}
	ip, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return caddyhttp.Error(http.StatusBadRequest, err)
	}
	c := l.acquire(ip, time.Now())
	if c == nil {
		return reject(w, window)
	}
	// Serialize only the authentication step. Files and open WebSockets
	// must never hold the lock or consume login attempts.
	allowed, err := l.check(ip, c, w, r)
	if err != nil || !allowed {
		return err
	}
	return next.ServeHTTP(w, r)
}

func (l *Limit) check(ip string, c *client, w http.ResponseWriter, r *http.Request) (bool, error) {
	defer l.release(ip, c)
	c.auth.Lock()
	defer c.auth.Unlock()
	if delay := c.retry(time.Now()); delay > 0 {
		return false, reject(w, delay)
	}
	if err := r.Context().Err(); err != nil {
		return false, err
	}
	ok := false
	err := l.Auth.ServeHTTP(w, r, caddyhttp.HandlerFunc(func(http.ResponseWriter, *http.Request) error {
		ok = true
		return nil
	}))
	var he caddyhttp.HandlerError
	if errors.As(err, &he) && he.StatusCode == http.StatusUnauthorized {
		c.failed(time.Now())
	}
	return ok, err
}

func reject(w http.ResponseWriter, delay time.Duration) error {
	w.Header().Set("Retry-After", strconv.Itoa(int(math.Ceil(delay.Seconds()))))
	w.Header().Set("Cache-Control", "no-store")
	http.Error(w, "Troppi tentativi. Riprova piu tardi.", http.StatusTooManyRequests)
	return nil
}
