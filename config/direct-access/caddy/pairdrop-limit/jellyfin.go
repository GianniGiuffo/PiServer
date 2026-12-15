package pairdroplimit

import (
	"net"
	"net/http"
	"time"

	"github.com/caddyserver/caddy/v2"
	"github.com/caddyserver/caddy/v2/caddyconfig/httpcaddyfile"
	"github.com/caddyserver/caddy/v2/modules/caddyhttp"
)

func init() {
	caddy.RegisterModule(&Jellyfin{})
	httpcaddyfile.RegisterHandlerDirective("jellyfin_login_limit", func(h httpcaddyfile.Helper) (caddyhttp.MiddlewareHandler, error) {
		h.Next()
		if h.NextArg() || h.NextBlock(0) {
			return nil, h.ArgErr()
		}
		return &Jellyfin{}, nil
	})
}

// Jellyfin is scoped to the login endpoints by the Caddyfile matcher.
type Jellyfin struct{ attempts }

func (*Jellyfin) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{ID: "http.handlers.jellyfin_login_limit", New: func() caddy.Module { return &Jellyfin{} }}
}

func (l *Jellyfin) Provision(caddy.Context) error {
	l.clients = make(map[string]*client)
	return nil
}

func (l *Jellyfin) ServeHTTP(w http.ResponseWriter, r *http.Request, next caddyhttp.Handler) error {
	ip, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return caddyhttp.Error(http.StatusBadRequest, err)
	}
	c := l.acquire(ip, time.Now())
	if c == nil {
		return reject(w, window)
	}
	defer l.release(ip, c)
	c.auth.Lock()
	defer c.auth.Unlock()
	if delay := c.retry(time.Now()); delay > 0 {
		return reject(w, delay)
	}
	if err := r.Context().Err(); err != nil {
		return err
	}
	// Stream the response unchanged. Only the status is needed, never the token.
	rec := caddyhttp.NewResponseRecorder(w, nil, nil)
	err = next.ServeHTTP(rec, r)
	switch rec.Status() {
	case http.StatusBadRequest, http.StatusUnauthorized, http.StatusForbidden, http.StatusNotFound:
		c.failed(time.Now())
	}
	return err
}
