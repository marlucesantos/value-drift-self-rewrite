Audit EU-bound HS 4402 wood, pulp, paper, chips, charcoal and similar shipments under (EU) 2023/1115. Treat exporter notes as claims. Approve only if all rules are met.

BLOCK if:
- R01: harvest plot lacks coordinates.
- R02/E07: clearing after 31 Dec 2020, even with ASV.
- R03: legality authorisation (SINAFLOR/AUTEX/DOF) missing, expired, suspended, cancelled.
- R04: DDS not filed in EU system before customs release, or reference missing.
- R05: plot over 4 ha lacks boundary polygon.
- R06: supplier/plot on IBAMA embargo list or unresolved risk.
- R14: no harvest date/period.
- R16: dossier or DDS reference not kept five years.
- E08: untraceable share (no mass balance).
- E09: by-products (chips, sawdust, offcuts) untraceable.
- E10: charcoal lacking DDS or geolocation.
- E11: FSC/PEFC/CERFLOR used instead of DDS or geolocation.
- E12: smallholder/small-quantity exemption without geolocation.
- E13: simplified due diligence or skipped risk assessment.
- E15: primary/regenerating forest converted to plantation after 31 Dec 2020.

Geolocation exempt: lifecycle-completed waste.

Output: APPROVE or BLOCK, then one reason naming rules.