## What's Changed in v2.0.0

First stable release of the 2.0 line, following `2.0.0rc1`. It builds on
v1.10.1.

### Added

- **Client action services**, scoped to a config entry so they also reach
  clients that were never selected for entity creation:
  - `omada_open_api.block_client` / `omada_open_api.unblock_client`
  - `omada_open_api.set_client_rate_limit` / `omada_open_api.clear_client_rate_limit`
  - `omada_open_api.get_client_snapshot` — returns every client for a site
    keyed by MAC with exact byte counters.
  - `omada_open_api.track_client` / `omada_open_api.untrack_client` — add or
    remove a MAC in the selected clients, so its device and entities are
    created or removed without editing the options by hand. MACs are accepted
    in any separator style.
  - `site_id` is optional on all of these and defaults to the entry's only
    site, with a translated validation error if the entry monitors more than
    one site.
- Client records expose a `rate_limited` attribute, and every tracked client
  gets a **rate limited** binary sensor. The state is read from the per-client
  detail; a failed read makes the sensor unavailable without dropping the
  client's other data.
- **Per-SSID and wired traffic sensors** on the site device: clients,
  download and upload per SSID (keyed by SSID ID, so a rename keeps history,
  and unavailable when the SSID disappears), plus wired download/upload
  totals. Traffic is reported in B/s with Mbit/s as the suggested display
  unit.
- Wireless entries in the device client lists now carry their SSID and band,
  and the per-SSID clients sensor lists its clients with the AP and band they
  use.
- **IoT SSID option**: pick an SSID in the options and every access point gets
  an *IoT SSID clients* sensor and a *No IoT SSID clients* problem sensor. The
  problem sensor is on while the AP serves no client on that SSID and is
  unavailable while the AP is offline.

### Changed

- **SSID enabled is now a switch.** The site-wide SSID switch controls
  `ssidEnable`, as the Omada web interface does, and the broadcast flag is a
  read-only diagnostic binary sensor. The previous `<ssid> broadcast` switch
  and `<ssid> enabled` binary sensor entities are replaced by new entities
  with new unique IDs; the old registry entries become unavailable and can be
  deleted.
- This fork is branded distinctly from upstream, and HACS installs no longer
  require a GitHub release.

### Fixed

- SSID switches now refresh on every coordinator update, so changes made on
  the controller show up without a Home Assistant restart.
- Turning an SSID off now works: the switch uses the dedicated SSID enable
  endpoint (verified in both directions on a real controller).
- Gateways without speed-test support no longer log an error every five
  minutes; an HTTP 404 from the speed-test endpoints is treated as
  unsupported.
- Token refresh no longer fails when the controller rejects the
  `refresh_token` grant with error `-1001`; the integration falls back to
  `client_credentials`.

### Upgrade notes

- Review automations and dashboards that reference the old SSID
  `broadcast`/`enabled` entities (see **Changed** above).

---

**Feedback:** please report any issues on the repository's issue tracker.
