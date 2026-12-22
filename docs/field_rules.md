# Field rules

What each field means, in one place. The rules reader, the model prompt, the labels under `eval/` and anyone checking an output by hand should all follow this page.

**project_name.** The project or job name as printed on the change order. The address is left out. If a packet spells the name in more than one way, use the one on the change order form itself.

**contract_number.** The identifier the document calls a contract, agreement or subcontract number. A project number, job number, bid number or purchase order number is not a contract number. If that is all the document has, the value is null.

**change_order_number.** A string. A CO prefix and leading zeros are dropped and number words become digits, so `02`, `CO 2` and `TWO` all give `"2"`. Any other prefix belongs to the number and is kept as printed, so `PCO 014` and `COR 22` stay as they are. So does a suffix or a revision that means something (`3A`, `4 Rev 1`).

**date.** The date of the change order itself, as `YYYY-MM-DD`. Contract dates, bid dates, meeting dates, completion dates and signature dates do not count. When a letter or email is itself the change order, its own date is used. A date such as 03/04/2025 is read month first unless the document shows that it writes the day first.

**requested_by.** The person or company that asked for the change, when the document says so. That covers wording such as requested by, ordered by, requesting party, initiated by, proposed by, submitted by and originator, the FROM line of a change request, and the writer of a letter or email that asks for the change. Being named as the contractor, the owner or the person who prepared the form is not enough, and then the value is null. When a person asks on behalf of a company, the person is given. A job title or a company behind the name is left out, and a title in front of it stays (`Chief Ann Lee`).

**description.** What is changing and why, in the document's own words. Headings, prices and signature text are left out.

**amount.** A signed number with no currency symbol. An increase is positive. A decrease, credit or deduct is negative. It is 0 when the document says the price does not change, and null when no figure is given or the price is still open. A not to exceed figure counts as the amount. When the change itself is not printed but the contract sums before and after it are, the difference is given and the document goes to a person.

**schedule_impact_days.** Whole days added to the contract time, negative when time is given back. Working days and calendar days are both reported as printed. Weeks are multiplied by seven. It is 0 when the document says the time does not change, and null when the document says nothing about time or leaves it open. A contract time before and after the change is treated like the contract sums above.

**approval_status.** One of four words, or null.

* `approved`: the document says it is approved or executed, or every signature line on the change order is signed. The signature of the contractor alone, without any other line, is not an approval.
* `pending`: it is waiting for a signature or a decision. A draft is pending and so is a change order that only some of the parties have signed.
* `rejected`: it was refused.
* `void`: it was cancelled, withdrawn or replaced by another one.
* null: there are no signature lines and nothing is said about approval.
