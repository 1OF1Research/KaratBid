# Published terms this mechanism sits beside

Desk research read 2026-12-16. No interviews, no users, no pilot, no
savings, no commercial pathway, and no novelty assertion: the search
behind this page is named below and is incomplete by construction.
Terms change; every figure here carries its source and date.

## What refiners publish

**Midwest Refineries** (own page, read 2026-12-16): 95% of pure gold
content at 100% of spot on the settlement day, zero refining, assay,
treatment or handling fees, no minimum; orders of 3 troy ounces or
more are melted and assayed; settlement by check, bank wire ($35
domestic, $60 international), or metal. Material is shipped in; the
payout basis is assayed content, not a stamp.
<https://midwestrefineries.com/gold-buyer-broker/>

**Dillon Gage** (own fee schedule dated 2026-03-11, and own FAQ, read
2026-12-16): gold of 40%+ purity pays 98% under 50 gross troy ounces
and 99% at 50+; a $250 minimum fee on all refining lots besides powder
lots; gold and silver assay $30 per lot; stone removal $5 per gross
troy ounce; weights listed are gross; fees may change without notice.
The FAQ gives high-grade karat scrap turnaround of 24 to 48 hours from
receipt. How the $250 minimum interacts with the percentage on a given
lot is not worked out on the schedule, so this page does not compute a
winner from it.
<https://dillongage.com/forms/RefiningFeeSchedule.pdf>
<https://dillongage.com/precious-metals-refining/faq-2/>

A comparison that read 20 buyers' own pages on 2026-12-03 found 8
publishing a payout rate for gold jewelry, with shapes ranging from a
flat percentage with no fees, to "up to" rates with payment-method
fees, to a percentage less a $200 processing fee and a minimum lot.
<https://14kgoldprice.com/gold-buyer-payouts>

The mechanism those pages share is the one KaratBid names: a headline
percentage is only one term. Minimum fees, assay and stone charges,
wire fees, lot minimums, gross-versus-assayed basis and the price day
all move what a seller receives, and a higher percentage with a
minimum fee can pay less on a small lot than a lower percentage with
none. That is arithmetic, not a market finding, and no seller has told
us it matters to them.

## Calculators and quote tools already public

Scrap-gold calculators are common and free, and some already compare a
buyer's net offer after fees against melt value, or model a percentage
plus a fixed lot fee:

- <https://goldcalculator.co/scrap-gold-calculator/> (melt value, then
  a buyer's net offer after fees compared with it)
- <https://www.onlinecalculatortools.com/scrap-gold-calculator.html>
  (percentage less one fixed fee, with its own limits stated)
- <https://goldkaratguide.com/scrap-gold-calculator/> (percentage
  comparison across karat lines)

So ranking quotes by quoted net is not new as arithmetic, and this
project does not claim it is. What the contract adds is narrower: the
reference snapshot, every quote's percentage and three deductions, the
seller's choice and the settlement transfer are recorded and
recomputable in one place, with settlement in a Stellar asset. Whether
any seller or refiner wants that is unknown.

## Where the quotes stop being comparable

- Assayed content versus nominal karat: refiners pay on assay; this
  contract prices a seller-stated karat and weight and assays nothing.
- Price day: settlement-day spot versus a snapshot frozen at lot
  creation for up to seven days.
- Reference: spot gold versus the USD price of one XAUM token, which
  is not spot melt and can differ from it.
- Minimum fees and lot minimums have no field here; three flat
  deductions are the whole quote shape.
- Shipping, insurance, stone removal, identity and compliance checks,
  and the physical handoff itself happen outside the contract, before
  or after payment, on trust the contract does not create.
- Payment today is check, wire or metal in the published terms above;
  a Stellar dollar asset appears in none of them.

## Synthetic scenario, kept separate

The recorded testnet lot (95% less 500.0000000 against 92% less
50.0000000, TESTDOLLAR, TESTNET.md) is synthetic and matches no
published schedule: the published shapes above are 95% with no fees,
or 98 to 99% with a $250 minimum fee and a $30 assay. It demonstrates
the arithmetic of a minimum-fee-like deduction, nothing about a real
lot, and no saving is claimed from it.

## Unknowns a real next step would need

Who the seller is and how often they ship; whether quotes are ever
sought from two refiners for one lot; who assays and who holds metal
between quote and payment; what a refiner would accept as a binding
quote; and whether a token payment is wanted at all. None of that is
answered here, and competitiveness follows from it, not from code.
