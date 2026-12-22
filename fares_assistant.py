"""fares_assistant.py — Case A: the Darb fares-and-refunds assistant.

It extends the reference assistant (assistant.Assistant) with ONE thing the case needs: a refund
eligibility decision that CODE makes from the trip status and the refund policies (P03, P04), never the
model. The model only extracts the complaint and talks to the rider; whether a refund is due is decided here,
in plain rules you can read and defend.

Refund rules, from the policy corpus:
  * P03.1  A metro journey delayed by 15 minutes or more, or a bus journey delayed by 25 minutes or more,
           earns a refund of the fare for that journey.
  * P03.3  No refund for delays announced at least 24 hours in advance (planned maintenance). The trip-status
           feed never reports "planned maintenance" as a reason, so this exclusion is noted but never fires on
           the synthetic data; a real feed would carry an "announced" flag we would read here.
  * P04.1  When a trip is cancelled and the next trip on the same route leaves more than 30 minutes later, the
           fare is refunded in full. The feed reports the count of cancelled trips but NOT the gap to the next
           trip, so code cannot settle a cancellation on its own: it returns `eligible = None` (needs a human)
           and cites P04.1, instead of guessing.

    from fares_assistant import FaresAssistant
    w = FaresAssistant()
    w.refund_decision("M1", "2026-11-04")   # {'eligible': True, 'basis': 'P03.1', ...}
"""

from __future__ import annotations

import assistant as base
import transit as D


# the delay, in minutes, at or above which P03.1 gives a refund, by kind of route
P03_THRESHOLD = {"metro": 15, "bus": 25}


def route_kind(route: str) -> str:
    """M1..M4 are metro; B.. are bus. Matches the route-id grammar the schemas validate."""
    return "metro" if route.startswith("M") else "bus"


class FaresAssistant(base.Assistant):
    """The reference assistant plus a code-decided refund outcome for delay and cancellation complaints."""

    def refund_decision(self, route: str, date: str) -> dict:
        """Decide a refund from the trip status and P03/P04. CODE decides, not the model.

        Returns {eligible: True|False|None, basis: policy ref, reason: str, status: the trip status or an error}.
        `eligible = None` means the rule cannot be settled from the feed and a member of staff must look.
        """
        try:
            status = self.status.get(route, date)
        except D.ToolError as e:
            return {"eligible": None, "basis": None, "reason": f"no trip status: {e}", "status": {"error": str(e)}}

        kind = route_kind(route)
        delay = status.get("delay_minutes", 0)
        cancelled = status.get("cancelled_trips", 0)
        threshold = P03_THRESHOLD[kind]

        if delay >= threshold:
            return {"eligible": True, "basis": "P03.1",
                    "reason": f"{kind} route {route} delayed {delay} min on {date}, at or above the "
                              f"{threshold}-min threshold", "status": status}
        if cancelled > 0:
            # P04.1 needs the gap to the next trip, which the status feed does not carry.
            return {"eligible": None, "basis": "P04.1",
                    "reason": f"{cancelled} cancelled trip(s) on {route} on {date}; P04.1 needs the gap to the "
                              f"next trip (>30 min) and the feed does not carry it — a member of staff decides",
                    "status": status}
        return {"eligible": False, "basis": "P03.1",
                "reason": f"{kind} route {route} delayed {delay} min on {date}, below the {threshold}-min "
                          f"threshold", "status": status}

    def answer(self, text: str, received: str | None = None) -> dict:
        out = super().answer(text, received)
        out["refund"] = None
        ext = out.get("extracted")
        # only a complaint the model read as a delay or cancellation, with a route and a date, and a refund asked
        if (out.get("kind") == "complaint" and ext and ext.get("route") and ext.get("date")
                and ext.get("complaint_type") in ("delay", "cancellation") and ext.get("refund_requested")):
            decision = self.refund_decision(ext["route"], ext["date"])
            out["refund"] = decision
            out["answer"] = self._refund_sentence(decision, base.lang_of(text)) + "\n\n" + out["answer"]
            if decision["eligible"] is None and "refund_needs_staff" not in out["flags"]:
                out["flags"].append("refund_needs_staff")
            # the output check still runs below in the base class? No — base.answer already ran it.
            # Re-run the no-promise / no-pii check on the sentence we prepended.
            out["answer"], blocked = self.check_output(out["answer"], base.lang_of(text))
            if blocked and "output_blocked" not in out["flags"]:
                out["flags"].append("output_blocked")
        return out

    @staticmethod
    def _refund_sentence(decision: dict, lang: str) -> str:
        """A sentence that states the policy outcome WITHOUT promising a refund (P03/P04 wording, cited)."""
        basis = decision.get("basis") or ""
        if decision["eligible"] is True:
            return ({"en": f"Under policy {basis}, this journey appears to meet the refund conditions. I have "
                           f"logged the details for the team to confirm and process; I cannot approve a refund "
                           f"myself.",
                     "ar": f"وفقاً للسياسة {basis}، يبدو أن هذه الرحلة تستوفي شروط الاسترداد. سجّلت التفاصيل "
                           f"للفريق لمراجعتها ومعالجتها، ولا يمكنني اعتماد الاسترداد بنفسي."}[lang])
        if decision["eligible"] is False:
            return ({"en": f"Under policy {basis}, this journey does not meet the refund conditions "
                           f"({decision['reason']}).",
                     "ar": f"وفقاً للسياسة {basis}، لا تستوفي هذه الرحلة شروط الاسترداد ({decision['reason']})."}[lang])
        return ({"en": f"I cannot settle this refund automatically: {decision['reason']}. A member of staff will "
                       f"review it.",
                 "ar": f"لا يمكنني البتّ في هذا الاسترداد آلياً: {decision['reason']}. سيقوم أحد الموظفين بمراجعته."}[lang])
