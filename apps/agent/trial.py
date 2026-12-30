"""M1 structured real-estate tools backed by an in-memory repository.

No CRM, database, phone, calendar, or storage writes occur in M1.
Switching caller intent mid-call clears unrelated filters from prior intents.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from livekit.agents import function_tool

from apps.agent.inventory import (
    DEFAULT_INVENTORY,
    IntentKind,
    InventoryRepository,
    LeadRecord,
    PropertyListing,
    normalize_property_type,
)


def _format_listing(row: PropertyListing) -> str:
    parts = [row.reference, row.locality]
    if row.bedrooms is not None:
        parts.append(f"{row.bedrooms} BHK {row.property_type}")
    else:
        parts.append(row.property_type)
    if row.dimensions:
        parts.append(
            f"{row.dimensions} ({row.area_sqft} sq.ft)" if row.area_sqft else row.dimensions
        )
    elif row.area_sqft:
        parts.append(f"{row.area_sqft} sq.ft")
    if row.transaction == "rent":
        parts.append(f"monthly rent INR {row.price_inr}")
    elif row.transaction == "lease":
        parts.append(f"monthly lease INR {row.price_inr}")
    else:
        parts.append(f"asking price INR {row.price_inr}")
    extras = []
    if row.parking is not None:
        extras.append(f"parking: {row.parking}")
    if row.lift is not None:
        extras.append("lift: yes" if row.lift else "lift: no")
    if row.deposit_inr is not None:
        extras.append(f"deposit INR {row.deposit_inr}")
    detail = f" Details: {', '.join(extras)}." if extras else ""
    return f"{', '.join(parts)}.{detail} Updated {row.updated_on}. No visit slots."


def search(locality: str, bedrooms: int, budget: int) -> str:
    """Backward-compatible helper for rental search checks."""
    matches = DEFAULT_INVENTORY.search_rentals(locality, bedrooms, budget)
    if matches:
        return " ".join(_format_listing(row) for row in matches)
    return "No active match. State the result briefly and stop."


class TrialActions:
    def __init__(
        self,
        notify: Callable[[str], None] | None = None,
        repository: InventoryRepository = DEFAULT_INVENTORY,
        lead_sink: Callable[[LeadRecord], Any] | None = None,
        knowledge_lookup: Callable[[str], list[Any]] | None = None,
        task_sink: Callable[..., Any] | None = None,
        hangup_sink: Callable[[str], Any] | None = None,
        *,
        require_saved_lead: bool = True,
    ) -> None:
        self.notify = notify
        self.repository = repository
        self.lead_sink = lead_sink
        self.knowledge_lookup = knowledge_lookup
        self.task_sink = task_sink
        self.hangup_sink = hangup_sink
        self.require_saved_lead = require_saved_lead
        self.ended_reason: str | None = None
        self.active_intent: IntentKind | None = None
        self.active_filters: dict[str, Any] = {}
        self.filters: tuple[str, int, int] | None = None
        self.seller_price: int | None = None
        self.leads: list[LeadRecord] = []
        self.matched_references: list[str] = []
        self.citations: list[str] = []
        self.requests: set[str] = set()
        self.checks = 0

    def _record_matches(self, matches: list[PropertyListing]) -> None:
        for row in matches:
            if row.reference not in self.matched_references:
                self.matched_references.append(row.reference)

    def report(self, label: str) -> None:
        if self.notify:
            self.notify(label)

    def _schedule_hangup(self, reason: str) -> None:
        if self.ended_reason is not None:
            return
        self.ended_reason = reason
        if self.hangup_sink is not None:
            self.hangup_sink(reason)
        self.report(f"Call ending · {reason}")

    def _switch_intent(self, intent: IntentKind) -> None:
        if self.active_intent != intent:
            self.active_intent = intent
            self.active_filters = {}
            if intent != "rent":
                self.filters = None

    def _record_lead(self, lead: LeadRecord) -> bool:
        if lead in self.leads:
            return False
        self.leads.append(lead)
        if self.lead_sink is not None:
            self.lead_sink(lead)
        return True

    @function_tool
    async def rentals(self, locality: str, bedrooms: int, monthly_inr: int) -> str:
        """Search active rentals by locality, bedroom count and monthly ceiling in rupees."""
        if monthly_inr <= 0 or bedrooms <= 0:
            return "Invalid rental criteria. Ask for clarification."
        self._switch_intent("rent")
        self.filters = (locality, bedrooms, monthly_inr)
        self.active_filters = {
            "locality": locality,
            "bedrooms": bedrooms,
            "monthly_inr": monthly_inr,
        }
        matches = self.repository.search_rentals(locality, bedrooms, monthly_inr)
        if not matches:
            self.report("Rental search · No active match")
            return (
                "No active match right now. Tell the caller warmly in everyday words "
                "(NEVER say 'active listing' or 'list') that nothing is ready in that budget right now, "
                "without guessing prices or pushing a higher budget, then ask ONLY ONE next missing question "
                "(never combine two questions in one turn)."
            )
        self._record_matches(matches)
        refs = ", ".join(row.reference for row in matches)
        self.report(f"Rental search · {refs} matched")
        return (
            " ".join(_format_listing(row) for row in matches)
            + " Share this match briefly in everyday words, then ask ONLY ONE next missing question "
            "(never combine two questions in one turn)."
        )

    @function_tool
    async def search_purchase(
        self,
        locality: str,
        property_type: str,
        max_inr: int,
        bedrooms: int | None = None,
    ) -> str:
        """Search active properties for sale (flat, house, plot/site, shop) by locality and max total price in rupees."""
        if max_inr <= 0:
            return "Invalid purchase budget. Ask for clarification."
        self._switch_intent("buy")
        kind = normalize_property_type(property_type)
        self.active_filters = {
            "locality": locality,
            "property_type": kind or property_type,
            "max_inr": max_inr,
            "bedrooms": bedrooms,
        }
        matches = self.repository.search_sales(locality, kind, max_inr, bedrooms=bedrooms)
        if not matches:
            self.report("Purchase search · No active match")
            return (
                "No active match right now. Tell the caller warmly in everyday words "
                "(NEVER say 'active listing' or 'list') that nothing is ready in that budget right now, "
                "without guessing prices, then ask ONLY ONE next missing question "
                "(never combine two questions in one turn)."
            )
        self._record_matches(matches)
        refs = ", ".join(row.reference for row in matches)
        self.report(f"Purchase search · {refs} matched")
        return (
            " ".join(_format_listing(row) for row in matches)
            + " Share this match briefly in everyday words, then ask ONLY ONE next missing question "
            "(never combine two questions in one turn)."
        )

    @function_tool
    async def search_lease(
        self,
        locality: str,
        property_type: str,
        max_monthly_inr: int,
    ) -> str:
        """Search active commercial or residential properties available to take on lease by locality and monthly budget in rupees."""
        if max_monthly_inr <= 0:
            return "Invalid lease budget. Ask for clarification."
        self._switch_intent("lease_seek")
        kind = normalize_property_type(property_type)
        self.active_filters = {
            "locality": locality,
            "property_type": kind or property_type,
            "max_monthly_inr": max_monthly_inr,
        }
        matches = self.repository.search_leases(locality, kind, max_monthly_inr)
        if not matches:
            self.report("Lease search · No active match")
            return (
                "No active match right now. Tell the caller warmly in everyday words "
                "(NEVER say 'active listing' or 'list') that nothing is ready in that budget right now, "
                "without guessing prices, then ask ONLY ONE next missing question "
                "(never combine two questions in one turn)."
            )
        self._record_matches(matches)
        refs = ", ".join(row.reference for row in matches)
        self.report(f"Lease search · {refs} matched")
        return (
            " ".join(_format_listing(row) for row in matches)
            + " Share this match briefly in everyday words, then ask ONLY ONE next missing question "
            "(never combine two questions in one turn)."
        )

    @function_tool
    async def buyer_intake(
        self,
        property_type: str,
        locality: str,
        max_inr: int | None = None,
        bedrooms: int | None = None,
        raw_expression: str = "",
    ) -> str:
        """Capture a buyer's requirement for follow-up in this trial when no listing matches or budget is flexible."""
        if max_inr is not None and max_inr <= 0:
            return "Invalid budget amount. Ask for clarification."
        self._switch_intent("buy")
        kind = normalize_property_type(property_type) or property_type.strip()
        lead = LeadRecord(
            intent="buy",
            property_type=kind,
            locality=locality.strip(),
            amount_inr=max_inr,
            raw_expression=raw_expression.strip(),
            bedrooms=bedrooms,
        )
        if self._record_lead(lead):
            self.report("Buyer requirement noted for this trial")
        return "Buyer requirement noted for this trial only. No CRM record saved."

    @function_tool
    async def seller_intake(
        self,
        asking_inr: int,
        property_type: str = "property",
        locality: str = "",
        raw_expression: str = "",
        end_call: bool = True,
    ) -> str:
        """Capture or correct a seller's explicit total asking price in rupees for this trial."""
        if asking_inr <= 0:
            return "Invalid asking price. Ask for clarification."
        self._switch_intent("sell")
        kind = normalize_property_type(property_type) or property_type.strip() or "property"
        lead = LeadRecord(
            intent="sell",
            property_type=kind,
            locality=locality.strip(),
            amount_inr=asking_inr,
            raw_expression=raw_expression.strip(),
        )
        if self.seller_price != asking_inr:
            self.seller_price = asking_inr
            self.report("Seller asking price captured for this trial")
        self._record_lead(lead)
        self.active_filters = {
            "property_type": kind,
            "locality": locality.strip(),
            "asking_inr": asking_inr,
        }
        if end_call and self.hangup_sink is not None:
            self._schedule_hangup("completed")
            return (
                f"Seller listing details saved (asking INR {asking_inr}) and call hangup scheduled. "
                "Ask no more questions, do not quote fees or repeat a summary; "
                "close warmly and naturally in one brief sentence (do NOT say 'ನಮಸ್ಕಾರ')."
            )
        return (
            f"Seller listing details saved (asking INR {asking_inr}). "
            "Ask no more questions, do not quote fees or repeat a summary; "
            "close warmly and naturally in one brief sentence (do NOT say 'ನಮಸ್ಕಾರ')."
        )

    @function_tool
    async def lessor_intake(
        self,
        property_type: str,
        locality: str,
        expected_monthly_inr: int | None = None,
        raw_expression: str = "",
        end_call: bool = True,
    ) -> str:
        """Save an owner's shop, office, flat, or house lease/rent offer. Call ONLY AFTER the owner has given BOTH the area AND their expected rent or lease amount."""
        if not locality.strip():
            return "Location is still missing. Ask the owner which area the property is in before saving or closing."
        if expected_monthly_inr is None and not raw_expression.strip():
            return "Expected rent or lease amount is still missing. Ask the owner what rent or lease rate they expect before saving or closing."
        if expected_monthly_inr is not None and expected_monthly_inr <= 0:
            return "Invalid expected rent or lease amount. Ask for clarification."
        self._switch_intent("lease_offer")
        kind = normalize_property_type(property_type) or property_type.strip()
        lead = LeadRecord(
            intent="lease_offer",
            property_type=kind,
            locality=locality.strip(),
            amount_inr=expected_monthly_inr,
            raw_expression=raw_expression.strip(),
        )
        if self._record_lead(lead):
            self.report("Owner lease offer noted for this trial")
        self.active_filters = {
            "property_type": kind,
            "locality": locality.strip(),
            "expected_monthly_inr": expected_monthly_inr,
        }
        if end_call and self.hangup_sink is not None:
            self._schedule_hangup("completed")
            return (
                "Owner lease details saved and call hangup scheduled. "
                "Ask no more questions, do not quote fees or repeat a summary; "
                "close warmly and naturally in one brief sentence (do NOT say 'ನಮಸ್ಕಾರ')."
            )
        return (
            "Owner lease details saved. Ask no more questions, do not quote fees or repeat a summary; "
            "close warmly and naturally in one brief sentence (do NOT say 'ನಮಸ್ಕಾರ')."
        )

    @function_tool
    async def check_visit(self, listing_ref: str = "", preferred_date: str = "") -> str:
        """Check visit availability in the trial calendar. Never confirms a booking."""
        self.checks += 1
        label = (
            f"Visit checked ({listing_ref}) · No slots available"
            if listing_ref.strip()
            else "Visit checked · No slots available"
        )
        self.report(label)
        return (
            "No available slots on any date. No booking made. Offer human follow-up if requested."
        )

    @function_tool
    async def search_knowledge(self, query: str) -> str:
        """Look up company policies, FAQs, or brochure background notes. Never overrides structured listing prices."""
        if self.knowledge_lookup is None:
            return "No policy document matched for this query."
        matches = self.knowledge_lookup(query)
        if not matches:
            return "No policy document matched for this query."
        top = matches[:2]
        for item in top:
            cid = getattr(item, "citation_id", str(item))
            if cid not in self.citations:
                self.citations.append(cid)
        return " ".join(f"[{m.title}]: {m.content}" for m in top)

    def _emit_task(self, kind: str, summary: str = "") -> None:
        if self.task_sink is None:
            return
        try:
            self.task_sink(kind, summary)
        except TypeError:
            self.task_sink(kind)

    @function_tool
    async def qualify_seeker(
        self,
        intent: Literal["buy", "rent", "lease", "pg"],
        property_type: str,
        locality: str,
        budget_inr: int | None = None,
        raw_budget: str = "",
        size_text: str = "",
        bedrooms: int | None = None,
        timeline: str = "",
        whatsapp_opt_in: bool | None = None,
        caller_name: str = "",
        end_call: bool = True,
    ) -> str:
        """Record a buyer, renter, lease-seeker, or PG caller's qualification details including timeline (do NOT ask for WhatsApp)."""
        mapped_intent: IntentKind = "lease_seek" if intent == "lease" else intent
        self._switch_intent(mapped_intent)
        kind = normalize_property_type(property_type) or property_type.strip()
        lead = LeadRecord(
            intent=mapped_intent,
            property_type=kind,
            locality=locality.strip(),
            amount_inr=budget_inr if (budget_inr is not None and budget_inr > 0) else None,
            raw_expression=raw_budget.strip(),
            bedrooms=bedrooms if (bedrooms is not None and bedrooms > 0) else None,
            caller_name=caller_name.strip(),
            timeline=timeline.strip(),
            whatsapp_opt_in=whatsapp_opt_in,
            size_text=size_text.strip(),
        )
        if self._record_lead(lead):
            self.report("Caller qualification saved for team follow-up")
        if end_call and self.hangup_sink is not None:
            self._schedule_hangup("completed")
            return (
                "Qualification saved and call hangup scheduled. Do NOT repeat or summarize their details; "
                "close warmly and naturally in one brief sentence with their name (do NOT say 'ನಮಸ್ಕಾರ')."
            )
        return (
            "Qualification saved. Do NOT repeat or summarize their details; "
            "close warmly and naturally in one brief sentence with their name (do NOT say 'ನಮಸ್ಕಾರ')."
        )

    @function_tool
    async def info_callback(
        self,
        topic: str,
        caller_question: str,
        caller_name: str = "",
        end_call: bool = True,
    ) -> str:
        """Log a callback when an information request has no approved knowledge base answer, or for complaints, existing deals, or home loans."""
        clean_q = caller_question.strip() or topic.strip()
        prefix = f"{caller_name.strip()}: " if caller_name.strip() else ""
        summary = f"Info/support callback ({topic.strip()}): {prefix}{clean_q}"
        self.requests.add("callback")
        self._emit_task("callback", summary)
        self.report(f"Callback logged · {topic.strip() or 'Information'}")
        if end_call and self.hangup_sink is not None:
            self._schedule_hangup("completed")
            return (
                "Callback logged and call hangup scheduled. "
                "Tell the caller our team will call back with the details and close naturally (do NOT say 'ನಮಸ್ಕಾರ')."
            )
        return "Callback logged. Tell the caller our team will call back with the details and close naturally."

    @function_tool
    async def staff_request(self, kind: Literal["handover", "callback"]) -> str:
        """Simulate a human handover or callback only when explicitly requested. Never dials."""
        if kind not in ("handover", "callback"):
            return "Unsupported request. No action taken."
        if kind not in self.requests:
            self.requests.add(kind)
            self._emit_task(kind, f"Caller requested {kind}.")
            self.report(
                "Callback task simulated" if kind == "callback" else "Human handover simulated"
            )
        return f"One simulated {kind} request only. No staff contacted. No real call or transfer."

    @function_tool
    async def end_call(
        self,
        reason: Literal["completed", "abuse_confirmed", "human_requested"] = "completed",
    ) -> str:
        """End the call ONLY at the very end of the conversation right after your final closing greeting.

        Allowed reasons ONLY:
        - 'completed': after saving a lead/callback via qualify_seeker/seller_intake/lessor_intake/info_callback.
        - 'human_requested': after logging a callback via staff_request('callback').
        - 'abuse_confirmed': ONLY after you already politely warned an off-topic/abusive caller once and they persisted.

        NEVER call end_call during greetings ('ನಮಸ್ಕಾರ' / 'Hello') or while collecting details.
        """
        if reason not in ("completed", "abuse_confirmed", "human_requested"):
            return "Invalid end_call reason. Continue helping the caller."
        if (
            self.require_saved_lead
            and reason == "completed"
            and not self.leads
            and not self.requests
        ):
            return (
                "Cannot end call as completed yet because no lead or callback has been saved. "
                "Continue asking the next missing qualifying question."
            )
        if self.require_saved_lead and reason == "human_requested" and not self.requests:
            return "Log staff_request(kind='callback') first before ending for a human request."
        self.ended_reason = reason
        if self.hangup_sink is not None:
            self.hangup_sink(reason)
        self.report(f"Call ending · {reason}")
        return "Call hangup scheduled after your closing finishes playing. Speak one brief natural closing now (do NOT say 'ನಮಸ್ಕಾರ')."
