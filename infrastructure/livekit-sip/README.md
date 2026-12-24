# Self-hosted LiveKit SIP on an India VPS (Plivo India)

This directory contains the self-hosted **LiveKit + `livekit-sip` + Redis** stack for running inbound Plivo India calls directly on your own India VPS (Mumbai or Bengaluru) without LiveKit Cloud.

## 1. India VPS firewall & media anchoring

Plivo India requires SIP signaling and RTP media to remain anchored in India (violations return Plivo error `4590`). Provision a VPS in **Mumbai** or **Bengaluru** with a static public IPv4 address and allow:

| Port / Protocol | Purpose | Restrict source? |
| --- | --- | --- |
| `5060/udp`, `5060/tcp` | SIP signaling from Plivo India | Yes — restrict to Plivo India SIP signaling IPs (`PLIVO_SIP_ALLOWED_IPS`) |
| `10000-20000/udp` | SIP RTP audio media | Plivo India media range / public RTP |
| `7880/tcp`, `7881/tcp`, `50000-50200/udp` | LiveKit WebRTC for staff browser | HTTPS proxy for `7880`, public WebRTC for staff |
| `6379/tcp` | Redis (`livekit-sip` state) | **Loopback `127.0.0.1` only** |

## 2. Configure and start the SIP stack

```bash
cd infrastructure/livekit-sip
cp livekit.yaml.example livekit.yaml
cp sip.yaml.example sip.yaml
# Edit livekit.yaml and sip.yaml with strong generated LIVEKIT_API_KEY and LIVEKIT_API_SECRET
docker compose -f docker-compose.sip.yml up -d
```

## 3. Configure `.env` (never commit secrets)

Add your private values to `.env` at the repository root (see `.env.example`):

```env
LIVEKIT_URL=wss://livekit.yourdomain.in
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
PLIVO_AUTH_ID=...
PLIVO_AUTH_TOKEN=...
PLIVO_PHONE_NUMBER=+91XXXXXXXXXX
PLIVO_SIP_ALLOWED_IPS=1.2.3.4/32,5.6.7.8/32
LIVEKIT_SIP_DOMAIN=sip.yourdomain.in
MYMANE_FALLBACK_STAFF_NUMBER=+91XXXXXXXXXX
MYMANE_PUBLIC_API_BASE_URL=https://api.yourdomain.in
```

## 4. Provision LiveKit SIP Inbound Trunk & Per-Call Room Dispatch

Run the idempotent provisioning script to restrict SIP ingress to your Plivo India number/IPs and dispatch each inbound call to a fresh isolated `call-` room with Dhvani:

```bash
python scripts/plivo_sip_setup.py --apply
```

Verify current trunks and dispatch rules without modifying anything:

```bash
python scripts/plivo_sip_setup.py --check
```

## 5. Point Plivo India to MyMane

In the Plivo console for your India test number:
- **Answer URL (`POST`):** `https://<your-api-domain>/api/telephony/plivo/answer`
- **Hangup / Event URL (`POST`):** `https://<your-api-domain>/api/telephony/plivo/events`
- **Fallback URL (`POST`):** `https://<your-api-domain>/api/telephony/plivo/answer?failover=1` (dials `MYMANE_FALLBACK_STAFF_NUMBER` directly if LiveKit SIP is unreachable).

All webhook requests are verified with Plivo Signature V3 (`X-Plivo-Signature-V3` + `X-Plivo-Signature-V3-Nonce`). Unsigned or tampered requests are rejected with `403`.
