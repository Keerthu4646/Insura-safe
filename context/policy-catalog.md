# policy-catalog.md — InsuraSafe Product Catalog (19 products)

> Seed catalog for policy-service (`products`, `product_versions`, `coverages`) and premium-service (initial rulesets),
> and the **public RAG corpus** (one policy wording + key-features document per product, `visibility=PUBLIC_PRODUCT`).
> Monetary figures are *illustrative, in INR*, pending confirmation of currency/jurisdiction (domain-context Open Q 1–2).
> Rates are starting placeholders for the actuarial team, not filed rates.

## Summary

| # | Code | Product | LOB | SI / benefit range | Term | Eligibility | Rating basis |
|---|------|---------|-----|--------------------|------|-------------|--------------|
| 1 | `MOT-PC-COMP` | Private Car Comprehensive | MOTOR | IDV 1 L – 1 Cr | 1 y (or 1+3 TP) | Private car ≤ 15 y old | IDV × OD rate(zone, cc, age) + TP fixed + add-ons − NCB |
| 2 | `MOT-PC-TP` | Private Car Third-Party Only | MOTOR | Statutory TP limits | 1 y / 3 y | Any registered car | Fixed by cc band |
| 3 | `MOT-TW-COMP` | Two-Wheeler Comprehensive | MOTOR | IDV 15 k – 5 L | 1 y / multi-year | ≤ 12 y old | IDV × OD rate(zone, cc, age) + TP − NCB |
| 4 | `MOT-CV-PKG` | Commercial Vehicle Package (goods carrier) | MOTOR | IDV 3 L – 75 L | 1 y | GVW ≤ 12 t | IDV × rate(GVW, usage, zone) + TP |
| 5 | `HLT-IND` | Health Shield — Individual | HEALTH | SI 3 L – 1 Cr | 1/2/3 y | 18–65 entry | per-mille(age band, SI, zone) + loadings |
| 6 | `HLT-FLT` | Health Shield — Family Floater | HEALTH | SI 5 L – 1 Cr | 1/2/3 y | Eldest 18–65, up to 2A+4C | eldest-age band × family-size factor |
| 7 | `HLT-SNR` | Senior Care Health | HEALTH | SI 3 L – 25 L | 1 y | 60–80 entry | age band, mandatory co-pay 20 % |
| 8 | `HLT-SUPTOP` | Super Top-Up | HEALTH | SI 5 L – 1 Cr over deductible 2–10 L | 1 y | 18–65 | SI, deductible, age band |
| 9 | `HLT-CI` | Critical Illness (benefit) | HEALTH | Lump sum 5 L – 1 Cr | 1/3/5 y | 18–60 | age, SI, smoker, gender |
| 10 | `HLT-GRP` | Group Health (employer) | HEALTH | SI 1 L – 10 L per member | 1 y | ≥ 7 members | per-life rate × census age mix × claims experience |
| 11 | `PA-IND` | Personal Accident Guard | PERSONAL_ACCIDENT | SI 5 L – 2 Cr | 1 y | 18–70 | SI × occupation class rate |
| 12 | `LIF-TERM` | Term Life Protect | LIFE | SA 25 L – 10 Cr | 10–40 y | 18–60 entry, max 75 at maturity | age, term, SA, smoker, gender, health class |
| 13 | `HOM-STD` | Home Secure (building + contents) | HOME | Building 10 L – 5 Cr, contents 1 L – 50 L | 1–5 y | Owner/tenant | SI × rate(construction, zone) |
| 14 | `TRV-INTL` | Global Travel | TRAVEL | Medical USD 50 k – 500 k | single trip ≤ 180 d / annual multi-trip | 6 m – 70 y | age band × days × destination zone |
| 15 | `TRV-STU` | Student Abroad | TRAVEL | Medical USD 100 k – 500 k | 1–2 y | 16–35, enrolled student | age × destination × duration |
| 16 | `CYB-PERS` | Personal Cyber Protect | CYBER | SI 50 k – 10 L | 1 y | 18+ | flat by SI band (+ family factor) |
| 17 | `PET-STD` | Pet Care (dogs & cats) | PET | SI 25 k – 2 L | 1 y | Pet 8 w – 8 y entry, microchipped | species, breed group, age |
| 18 | `GAD-MOB` | Gadget Protect (mobile/laptop) | GADGET | Invoice value 10 k – 3 L | 1 y | Device ≤ 6 m old at purchase | invoice value × device-type rate |
| 19 | `COM-SHOP` | Shopkeeper Package (SME) | COMMERCIAL | Stock + building 5 L – 5 Cr | 1 y | Retail shop, non-hazardous trade | SI × occupancy rate × fire zone |

> Release-1 subset to be confirmed (domain-context Open Q 5).

---

## Product details

### 1. MOT-PC-COMP — Private Car Comprehensive
* **Covers:** Own damage (accident, fire, theft, flood, cyclone, riot); third-party liability (death/injury unlimited per statute, property damage limit); compulsory personal accident for owner-driver.
* **Add-ons (riders):** `ZERO_DEP`, `ENGINE_PROTECT`, `RTI` (return to invoice), `RSA` (roadside assistance), `CONSUMABLES`, `NCB_PROTECT`, `KEY_REPLACE`.
* **Exclusions:** wear & tear, mechanical breakdown, drunk/unlicensed driving, consequential loss, use outside permitted purpose, war/nuclear.
* **Deductible:** compulsory (1 000 ≤ 1500 cc, 2 000 > 1500 cc) + voluntary options.
* **Risk details schema:** registration_no, make, model, variant, fuel, cc, manufacture_year, registration_city/zone, previous_insurer, previous_ncb_pct, claims_last_year, anti_theft_device, driver_age.
* **Claim docs:** claim form, driving licence, RC, FIR (theft/third-party), repair estimate, photos, final bill.

### 2. MOT-PC-TP — Private Car Third-Party Only
* **Covers:** Statutory third-party liability only. **No** own-damage. Owner-driver PA optional.
* **Claim docs:** FIR, driving licence, RC, court summons/notice.

### 3. MOT-TW-COMP — Two-Wheeler Comprehensive
* As MOT-PC-COMP adapted for two-wheelers; add-ons `ZERO_DEP`, `RSA`, `PILLION_PA`.
* **Exclusions:** racing, riding without valid licence, under influence.

### 4. MOT-CV-PKG — Commercial Vehicle Package
* **Covers:** OD, TP, driver/cleaner PA, goods-in-transit (rider `GIT`).
* **Risk details:** permit type, GVW, route radius, fleet size. Loadings for overnight parking unsecured, hazardous goods.

### 5. HLT-IND — Health Shield Individual
* **Covers:** in-patient hospitalisation (room rent single private AC), pre-hospitalisation 60 d, post 180 d, day-care procedures, AYUSH, ambulance, organ donor, domiciliary, annual health check-up, restore benefit 100 %.
* **Riders:** `OPD`, `MATERNITY` (waiting 24 m), `CI_RIDER`, `PA_RIDER`, `ROOM_UPGRADE`.
* **Waiting periods:** initial 30 d (not accidents), specified diseases 24 m, PED 36 m (proposed defaults).
* **Exclusions:** cosmetic, obesity treatment (unless criteria), self-inflicted injury, substance abuse, experimental treatment, war.
* **Discounts:** `WELLNESS` up to 10 %, `LONG_TERM`, `ONLINE`. **NCB:** +10 % SI per claim-free year to 100 %.
* **Claim docs:** discharge summary, bills, prescriptions, investigation reports, ID proof, cancelled cheque (reimbursement); pre-auth form (cashless).

### 6. HLT-FLT — Health Shield Family Floater
* Same covers as HLT-IND, SI shared across members; member add/remove via endorsement; child dependent to 25 y.

### 7. HLT-SNR — Senior Care Health
* Entry 60–80, pre-policy medical check mandatory above SI 10 L; co-pay 20 % mandatory; PED waiting 12 m (proposed); sub-limits on cataract, knee replacement.

### 8. HLT-SUPTOP — Super Top-Up
* Pays aggregate hospital expenses in a policy year **above deductible** (deductible satisfied by any policy or self-pay). Same exclusions as HLT-IND.

### 9. HLT-CI — Critical Illness
* **Benefit:** lump sum on first diagnosis of listed illnesses (e.g. cancer of specified severity, first heart attack, stroke with permanent symptoms, kidney failure, major organ transplant, ~20–32 conditions — list per wording), survival period 30 d, waiting 90 d.
* **Claim docs:** diagnosis reports, specialist certificate, ID, bank details.

### 10. HLT-GRP — Group Health (employer)
* Census upload (CSV) on quote; maternity day-1 option; PED covered from day 1 option; claims experience-rated renewal.
* Employer is policyholder; employees as insured members with self-service e-cards.

### 11. PA-IND — Personal Accident Guard
* **Covers:** accidental death 100 %, permanent total disablement 100 %, permanent partial disablement per scale, temporary total disablement weekly benefit (rider), child education benefit, hospital cash.
* **Occupation classes:** 1 (office), 2 (field/light manual), 3 (heavy manual) loading; class 4 (hazardous) declined.

### 12. LIF-TERM — Term Life Protect
* **Benefit:** sum assured on death within term; options `LEVEL`, `INCREASING`, `RETURN_OF_PREMIUM`; riders `ADB` (accidental death), `WOP` (waiver of premium on disability), `CI_RIDER`, `TERMINAL_ILLNESS`.
* **Underwriting:** medicals above SA thresholds (TBD), financial underwriting (income multiple ≤ 25×), tobacco test.
* **Exclusions:** suicide within 12 months (refund per regulation), non-disclosure.
* **Claim docs:** death certificate, claimant ID, nominee bank proof, medical records / FIR & post-mortem (accidental death).

### 13. HOM-STD — Home Secure
* **Covers:** fire & allied perils, earthquake, flood, storm, burglary, accidental damage (contents rider), alternate accommodation, public liability, jewellery & valuables (declared, sub-limit).
* **Exclusions:** wilful damage, gradual deterioration, unoccupied > 60 d for burglary, war, pollution.
* **Risk details:** construction type, built-up area, year built, floor, security features, location pin/zone.

### 14. TRV-INTL — Global Travel
* **Covers:** emergency medical & evacuation, repatriation, trip cancellation/curtailment, baggage loss/delay, passport loss, personal liability, flight delay, adventure sports (rider).
* **Zones:** worldwide incl. US/Canada, worldwide excl. US/Canada, Asia, Schengen-compliant cover option.
* **Claim docs:** boarding passes, PIR (baggage), medical bills, police report, airline letters.

### 15. TRV-STU — Student Abroad
* Adds study interruption, sponsor protection, bail bond, compassionate visit; university-mandated minimum cover check.

### 16. CYB-PERS — Personal Cyber Protect
* **Covers:** unauthorised digital transactions (bank/card/UPI fraud), identity theft costs, phishing & email spoofing loss, cyber-extortion, social-media/reputation restoration, legal costs, counselling.
* **Conditions:** report to bank within 72 h and to cyber-police; MFA enabled on accounts.
* **Exclusions:** losses from voluntary sharing of credentials knowingly with fraudster for gain, business accounts, crypto assets.

### 17. PET-STD — Pet Care
* **Covers:** vet treatment for accident & illness, surgery, third-party liability, death due to accident/illness (benefit), theft/straying (rider), boarding fees during owner hospitalisation.
* **Waiting:** illness 30 d, specific conditions 12 m; no cover for pre-existing conditions; breed-specific hereditary conditions per wording.

### 18. GAD-MOB — Gadget Protect
* **Covers:** accidental & liquid damage, screen damage, theft (with FIR), extended warranty (rider). Depreciation scale per month of device age. Max 2 claims/year.

### 19. COM-SHOP — Shopkeeper Package
* **Sections:** fire & allied perils (building, stock), burglary, money in transit/safe, plate glass, electronic equipment, public liability, employee fidelity (rider), business interruption (rider).

---

## RAG corpus generation (seed)

For each product the document-service seed job generates and uploads to Blob `policies/{tenant}/_products/{code}/`:

| Document | doc_type | Visibility |
|----------|----------|-----------|
| Policy wording v1 (PDF from template) | POLICY_WORDING | PUBLIC_PRODUCT |
| Key features / customer information sheet | BROCHURE | PUBLIC_PRODUCT |
| FAQ (20–30 Q/A) | BROCHURE | PUBLIC_PRODUCT |
| Claims guide (process + documents) | BROCHURE | PUBLIC_PRODUCT |
| Underwriting guideline (internal) | OTHER | STAFF_ONLY |

Plus, for synthetic test tenants: 200 sample customers with quotes, issued policies (schedules v1/v2 via endorsements),
renewal/grace/lapse notices and claims letters — all generated, versioned and indexed, used by the RAG golden set.
