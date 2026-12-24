"""Idempotent LiveKit SIP Inbound Trunk & per-call Room Dispatch provisioning for Plivo India.

Connects to your self-hosted LiveKit server (LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET),
restricts SIP ingress to PLIVO_PHONE_NUMBER and PLIVO_SIP_ALLOWED_IPS, and creates a
SIPDispatchRuleIndividual so every inbound call gets a fresh isolated `call-` room with Dhvani.

Usage:
    python scripts/plivo_sip_setup.py --check
    python scripts/plivo_sip_setup.py --apply
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from livekit import api
from livekit.protocol import room as room_proto
from livekit.protocol import sip as sip_proto

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps import config

TRUNK_NAME = "mymane-plivo-india-inbound"
DISPATCH_NAME = "mymane-plivo-india-dispatch"
ROOM_PREFIX = "call-"


def build_inbound_trunk_request(
    phone_number: str,
    allowed_ips: list[str],
) -> sip_proto.CreateSIPInboundTrunkRequest:
    """Construct a restricted LiveKit SIP Inbound Trunk request for Plivo India."""
    trunk = sip_proto.SIPInboundTrunkInfo(
        name=TRUNK_NAME,
        numbers=[phone_number],
        allowed_addresses=allowed_ips,
    )
    return sip_proto.CreateSIPInboundTrunkRequest(trunk=trunk)


def build_dispatch_rule_request(
    trunk_ids: list[str],
    agent_name: str = config.AGENT,
) -> sip_proto.CreateSIPDispatchRuleRequest:
    """Dispatch each inbound SIP call into its own fresh isolated room with Dhvani."""
    return sip_proto.CreateSIPDispatchRuleRequest(
        name=DISPATCH_NAME,
        trunk_ids=trunk_ids,
        rule=sip_proto.SIPDispatchRule(
            dispatch_rule_individual=sip_proto.SIPDispatchRuleIndividual(
                room_prefix=ROOM_PREFIX,
            )
        ),
        room_config=room_proto.RoomConfiguration(
            agents=[api.RoomAgentDispatch(agent_name=agent_name)]
        ),
    )


async def run_setup(*, apply: bool) -> dict[str, Any]:
    missing_lk = [
        k for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET") if not os.getenv(k)
    ]
    missing_plivo = config.plivo_missing()
    if missing_lk or missing_plivo:
        raise SystemExit(
            "Missing required environment variables: " + ", ".join(missing_lk + missing_plivo)
        )

    phone = os.environ["PLIVO_PHONE_NUMBER"].strip()
    allowed_ips = config.plivo_allowed_ips()
    lk = api.LiveKitAPI()
    try:
        trunks_resp = await lk.sip.list_sip_inbound_trunk(sip_proto.ListSIPInboundTrunkRequest())
        rules_resp = await lk.sip.list_sip_dispatch_rule(sip_proto.ListSIPDispatchRuleRequest())

        existing_trunk = next((t for t in trunks_resp.items if t.name == TRUNK_NAME), None)
        existing_rule = next((r for r in rules_resp.items if r.name == DISPATCH_NAME), None)

        created_trunk = False
        created_rule = False

        if apply:
            if existing_trunk is None:
                existing_trunk = await lk.sip.create_sip_inbound_trunk(
                    build_inbound_trunk_request(phone, allowed_ips)
                )
                created_trunk = True
            if existing_rule is None:
                existing_rule = await lk.sip.create_sip_dispatch_rule(
                    build_dispatch_rule_request([existing_trunk.sip_trunk_id])
                )
                created_rule = True

        return {
            "mode": "apply" if apply else "check",
            "sipDomain": os.environ["LIVEKIT_SIP_DOMAIN"].strip(),
            "allowedIpCount": len(allowed_ips),
            "inboundTrunk": {
                "name": TRUNK_NAME,
                "present": existing_trunk is not None,
                "id": existing_trunk.sip_trunk_id if existing_trunk else None,
                "created": created_trunk,
            },
            "dispatchRule": {
                "name": DISPATCH_NAME,
                "roomPrefix": ROOM_PREFIX,
                "agentName": config.AGENT,
                "present": existing_rule is not None,
                "id": existing_rule.sip_dispatch_rule_id if existing_rule else None,
                "created": created_rule,
            },
        }
    finally:
        await lk.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Configure self-hosted LiveKit SIP for Plivo India"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--check", action="store_true", help="Inspect current SIP trunk and dispatch"
    )
    group.add_argument("--apply", action="store_true", help="Create missing SIP trunk and dispatch")
    args = parser.parse_args()
    result = asyncio.run(run_setup(apply=args.apply))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
