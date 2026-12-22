"""Read the nine fields with plain rules, no model involved."""

from __future__ import annotations

from dataclasses import dataclass, field

from .evidence import Context, Reading
from .layout import Document
from .labels import join_labels, pair_columns
from .mentions import look_again
from .readers.amount import Sums, contract_sums, read_amount, read_figures
from .readers.approval import read_status
from .readers.contract_number import read_contract_number
from .readers.days import Timeline, read_days
from .readers.description import read_description
from .readers.order_date import read_date
from .readers.order_number import read_order_number
from .readers.project_name import read_project_name
from .readers.requester import read_requester


@dataclass
class Extraction:
    """The nine readings plus what the checks need to know."""

    context: Context
    fields: dict[str, Reading]
    sums: Sums                                             # the contract sums printed around the change
    timeline: Timeline = field(default_factory=Timeline)   # the contract time printed around the change
    signatures: dict = field(default_factory=dict)         # how many signature lines are signed and blank


def read(doc: Document) -> Extraction:
    """Read a document with rules alone."""
    context = Context(join_labels(pair_columns(doc)))
    number = read_order_number(context)
    figures = read_figures(context, number.value)
    sums = contract_sums(context, figures)
    days, timeline = read_days(context, number.value)
    status, signatures = read_status(context, number.value)
    fields = {
        "project_name": read_project_name(context),
        "contract_number": read_contract_number(context),
        "change_order_number": number,
        "date": read_date(context),
        "requested_by": read_requester(context, number.value),
        "description": read_description(context),
        "amount": read_amount(context, figures, sums, number.value),
        "schedule_impact_days": days,
        "approval_status": status,
    }
    fields = {name: look_again(name, reading, context) for name, reading in fields.items()}
    return Extraction(context, fields, sums, timeline, signatures)
