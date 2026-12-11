# Fryday - Product Launch & Monetization Plan

Status: working plan, 2026-12. Owner: SSP.
Goal: take Fryday from a complete operations platform to a paid, launch-ready product on a lean budget.

> Research note: live web search was unavailable while this was written, so competitor price points are not quoted as facts. The numbers below are planning assumptions based on common SaaS packaging practice and MUST be validated with customer interviews before publishing a price.

---

## 1. Positioning

**One-line pitch:** Fryday is the HR + PMO operating system that turns attendance, Scrum, EOD, tasks and blockers into an exception-first review and an audited monthly sign-off.

**Why buyers switch:** the HR score, the PMO score and the management sign-off live in one traceable record instead of five spreadsheets, two WhatsApp groups and a PDF.

**Ideal customer profiles (ICP):**

| Segment | Size | Buyer | Why |
|---|---|---|---|
| IT services / software agencies | 30-500 employees | Delivery head, PMO lead, HR head | They already run Scrum + HRMS + monthly reviews |
| Staffing / consulting firms | 25-300 | HR + operations head | Attendance, bench and delivery visibility |
| Captive centers / GCCs | 100-1,000 | HR ops + PMO office | Auditability and role separation |
| HR consultancies | 10-100 | Founder / partner | They can resell Fryday to their clients |

**Beachhead recommendation:** 50-200 employee Indian IT services firms. One buyer can be found (PMO lead), the pain is weekly, and the product already matches their workflow. Expand to GCCs and HR consultancies after the first 10 paying customers.

**Differentiators:**
1. HR and PMO in one record, with three independent sign-off gates.
2. Evidence-linked scores (every number traces to source rows).
3. Role-safe by construction (employee self-only, PM project scope, HR directory, SA full).
4. Works offline and installs as an app - rare in this category.
5. Self-hosted or managed deployment (data stays where the customer wants it).

---

## 2. Pricing and packaging

### Recommended model: per-employee-per-month with a platform minimum

Why: HR/PMO buyers understand per-employee pricing, it scales with customer value, and it survives small teams. Offer annual billing with ~2 months free.

| Plan | Monthly | Included | Target |
|---|---|---|---|
| **Free** | ₹0 | Up to 10 employees, 1 admin, 30-day history, community support | Trials, small teams, SEO funnel |
| **Starter** | ₹3,499 / mo | Up to 50 employees, 3 admins, all core modules, email support | 10-50 employee firms |
| **Growth** | ₹8,999 / mo | Up to 200 employees, unlimited staff admins, exports, priority email | 50-200 |
| **Scale** | ₹18,999 / mo | Up to 500 employees, SSO add-on, 12-month audit retention, onboarding call | 200-500 |
| **Enterprise** | Custom | 500+, dedicated deployment, DPA, SLA, security review | GCC / large |

Optional add-ons: extra 100 employees (₹4,000/mo), SSO (₹2,500/mo), dedicated/on-prem deployment (₹25,000+ setup), data migration (₹15,000 one-time), training (₹5,000/session), priority support (₹3,000/mo).

Annual billing: 20% off. 14-day trial, no credit card. Pilot offer for the first 5 customers: 3 months at 50% in exchange for a case study.

### Validation before publishing
- Interview 10 ICP buyers (5 PMO/delivery, 5 HR). Ask what they pay today for HRMS, PM tools and spreadsheets.
- Run 3 pilots at a discounted rate; measure willingness to pay at renewal.
- Test two price points (₹3,499 vs ₹4,999 entry) with a simple landing page and sales calls.
- Compare against HRMS, PM tools and HR consultancies - not against free spreadsheets.

### Billing mechanics (lean)
- Phase 1 (first 10 customers): sales-led. Quote, invoice with GST, collect via Razorpay payment links or bank transfer, activate via admin. No billing code needed.
- Phase 2: Razorpay Subscriptions (India) + Stripe (global), customer portal, dunning, plan entitlements.
- Taxes: 18% GST for Indian customers; export of services can be zero-rated with LUT - confirm with an accountant.
- Terms: monthly or annual, 30-day notice, no refund on partial months, 14-day trial.

---

## 3. Unit economics (lean launch)

| Cost | Monthly (starting) | Notes |
|---|---|---|
| VPS (4 vCPU / 8 GB) | $40-60 | Docker deployment, app + worker + Postgres + Caddy |
| Domain + DNS | ~$1-2 | $12-20/year |
| Email / SMTP | $0-20 | Transactional email |
| Backup storage | $5-10 | Off-host object storage (required) |
| Monitoring / uptime | $0-30 | UptimeRobot free, Sentry free tier |
| Code signing certificate | $0-35/mo | Annual certificate; required for trust |
| Support / onboarding time | founder time | Price accordingly |
| **Total cash** | **~$60-160/mo** | Before salaries |

At ₹3,499/mo (~$42), one Starter customer covers infrastructure; five cover a modest salary. Break-even on infra ≈ 3-4 customers. Gross margin above 85% once support hours are controlled.

One-time launch costs: legal documents (₹15-40k if reviewed by a lawyer), privacy/security review, brand assets (existing), signing certificate, optional pen test (₹50k-2L - defer until enterprise deals demand it).

---

## 4. Product readiness gaps (research findings)

The platform is functionally strong (95 tests, full RBAC, audit, offline, desktop app). These are the gaps between "complete app" and "sellable product".

### P0 - must have before the first paying customer
1. **Password reset / email verification.** Password reset is implemented (single-use, 30-minute signed token, all sessions revoked, generic responses that prevent account enumeration). Email verification for new accounts remains.
2. **Self-serve signup or a documented invite flow.** For the first customers, invite-only is acceptable: a signed pilot agreement + admin-created users. Document it and make the first-run onboarding smooth.
3. **Tenant/onboarding package.** One deployment per customer (self-hosted or managed), with a setup script, seed data and an onboarding wizard (organization name, employees import, roles, weights, SMTP).
4. **Legal pages:** Terms of Service, Privacy Policy, DPA template, Cookie policy (only if cookies beyond essentials are added), Refund policy. Have a lawyer review once.
5. **Billing/entitlement mechanism:** even a simple `plan` + `employee_limit` setting enforced in admin, plus manual invoicing.
6. **Signed installer.** The build is currently unsigned. Purchase a certificate (OV is enough; EV reduces SmartScreen warnings) and set `CSC_LINK` / `CSC_KEY_PASSWORD`.
7. **Monitoring & alerting:** Sentry (or equivalent), uptime checks, disk/backup alerts, log retention. `SYSTEM_ERROR` audit entries already exist.
8. **Backup & disaster recovery runbook:** off-host backups, restore drill, RPO/RTO documented.
9. **Support channel:** support@ inbox, response SLA, status page, known-issues page.
10. **Demo workspace + sales assets:** a seeded demo deployment, 10-minute demo script, one-pager, security questionnaire answers, pricing page.

### P1 - first 90 days
- SSO/OIDC, 2FA recovery codes.
- Data retention and export controls (customer data export and deletion).
- In-app changelog and announcements.
- Usage limits (employees, storage) and plan banner.
- Customer health dashboard (logins, EOD compliance).
- Referral / partner program for HR consultancies.
- Public docs site and SEO landing pages.

### P2 - later
- Webhooks / public API, marketplace integrations (Slack, Teams).
- Native mobile packages if store distribution is needed.
- AI copilot expansion (aggregate-only context).
- Multi-language UI (Hindi first).

---

## 5. Launch checklist (A to Z)

### Legal & business
- [ ] Legal entity + bank account + GST registration
- [ ] Terms of Service, Privacy Policy, DPA, Refund policy reviewed
- [ ] Trademark search for "Fryday" (name may be common - consider a suffix)
- [ ] MIT license retained for the code; commercial terms cover the hosted service
- [ ] Copyright/credit line: "© 2026 Fryday · Powered by SSP"

### Security
- [ ] Code-signing certificate and signed installer
- [ ] Penetration test or at least an external security review before enterprise sales
- [ ] Dependency audit (`npm audit`, `pip-audit`) in CI
- [ ] Rotate `SECRET_KEY`, SMTP and AI keys; store in a secret manager
- [ ] Confirm 2FA, lockout, session revocation, CSRF, upload validation on the deployed instance
- [ ] Backup encryption + restore drill
- [ ] Incident response contact and disclosure policy (SECURITY.md)

### Infrastructure & operations
- [ ] Production domain + HTTPS + HSTS
- [ ] Managed Postgres or verified backup volume
- [ ] Off-host backups and monitoring
- [ ] Log rotation and retention
- [ ] Status page and on-call contact
- [ ] Runbook: deploy, rollback, restore, rotate keys

### Product
- [x] Password reset (email link, single-use token)
- [ ] Email verification for new accounts
- [ ] Onboarding wizard and demo data
- [ ] Plan limits enforced
- [ ] Empty states, error states and mobile QA on every view
- [ ] Browser QA: Chrome, Edge, Firefox, Safari; Android and iOS PWA install
- [ ] Accessibility pass (labels, keyboard, contrast, focus trap in dialogs)

### Billing & sales
- [ ] Razorpay/Stripe account, invoices, GST, payment links
- [ ] Pricing page and plan comparison
- [ ] Trial agreement and pilot contract template
- [ ] CRM (a spreadsheet is fine) and lead list of 100 ICP companies
- [ ] Demo video (3-5 min) and 10-minute live demo script

### Growth & analytics
- [ ] Search Console + Bing Webmaster + sitemap submission
- [ ] Analytics (Plausible or GA4) with signup events
- [ ] SEO landing pages and blog plan
- [ ] LinkedIn company page + founder profile, Product Hunt launch
- [ ] Directory listings (SaaS directories, India startup directories)

---

## 6. SEO and GEO plan

### Implemented now in the product
- Descriptive title/description, canonical, robots meta.
- Open Graph + Twitter cards and a generated 1200x630 social image (`app/static/og-image.png`).
- JSON-LD `SoftwareApplication` + `FAQPage` structured data.
- `/robots.txt` with sitemap reference, `/sitemap.xml`.
- `/llms.txt` so AI answer engines can describe Fryday accurately (GEO).
- Installable PWA manifest, theme color and optimized static assets.

### What to build next (highest traffic impact)
1. **A public marketing surface.** Right now only the login page is public, which caps SEO. Add public pages: `/` marketing home (or `/welcome`), `/features`, `/pricing`, `/solutions/hr`, `/solutions/pmo`, `/security`, `/docs` and `/blog`.
2. **Keyword clusters:**
   - "HR and PMO software", "employee performance management software India", "attendance and EOD tracking", "monthly performance review software", "HRMS + project delivery", "PMO dashboard".
   - Long-tail comparison and template pages: "salary increment letter template", "performance improvement plan template", "EOD report format", "Scrum report template".
3. **Content engine:** 2 posts per month. Case studies, how-tos, templates, product updates. Repurpose each into LinkedIn posts and short videos.
4. **Structured data everywhere:** `Article` for posts, `FAQPage` for pricing, `BreadcrumbList`, `Organization` with logo and sameAs links.
5. **GEO (generative engine optimization):** keep `llms.txt` current, publish clear factual pages (what it does, pricing, who it is for), earn mentions on review sites and Reddit/LinkedIn, and keep the docs public. AI engines cite consistent, well-structured sources.
6. **Backlinks:** HR/PMO blogs, SaaS directories, startup directories, partner consultancies, guest posts, Product Hunt, Hacker News "Show HN".
7. **Technical SEO:** Core Web Vitals, unique titles per page, internal links, image alt text, no duplicate content, 404 page, breadcrumbs, hreflang if you go global.
8. **Measurement:** Search Console impressions/CTR, organic signups, activation rate, keyword rankings. Review monthly and double down on pages that convert.

Target: first 90 days - 20 indexed pages, 1,000 monthly organic impressions, 25 trial signups. First year - 10,000 monthly impressions, 100 signups.

---

## 7. Go-to-market motion

Primary: sales-led product demo for HR/PMO buyers, with a free trial.
Secondary: product-led free tier for small teams, which doubles as an SEO funnel.

Weekly rhythm:
- Monday: 20 outbound messages (LinkedIn + email) to PMO/HR leaders.
- Wednesday: 5 demos.
- Friday: publish one content piece + one customer discovery call.
- Monthly: review pricing, churn and trials.

Partner channel: HR consultancies and PMO consultancies can resell Fryday to their clients with a 20-30% margin. This is the cheapest distribution for a small team.

---

## 8. Metrics

| Funnel stage | Metric | 90-day target |
|---|---|---|
| Acquisition | Organic impressions / site visits | 1,000 impressions, 300 visits |
| Signup | Trials started | 25 |
| Activation | First upload + first cockpit review | 60% of trials |
| Retention | Weekly active managers | 50% |
| Revenue | Paying customers / MRR | 3 customers / ₹15k MRR |
| Trust | Support response < 24 h, uptime 99.5% | 100% |

---

## 9. 30 / 60 / 90 day plan

**Days 0-30**
- Legal pages + pricing page + demo workspace.
- Signed installer, monitoring, off-host backups, support inbox.
- 10 customer interviews; refine pricing.
- Launch the public marketing pages + SEO basics.

**Days 31-60**
- Fix P0 gaps (password reset, onboarding wizard, plan limits).
- 3 pilots running; collect case-study evidence.
- Billing via payment links; first invoice.
- Publish 4 SEO pages/posts.

**Days 61-90**
- Convert pilots to paid; publish 1 case study.
- Product Hunt + LinkedIn launch.
- Decide on SSO, retention controls and next integrations from customer requests.
- Review unit economics and adjust price.

---

## 10. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| No signed installer | SmartScreen distrust, lost sales | Buy an OV/EV certificate before launch |
| Single founder bandwidth | Slow support | Limit onboarding to 5 customers/month; use docs and templates |
| Data breach / bad backup | Existential | Off-host encrypted backups, restore drills, least privilege, audit |
| Pricing too low | No margin | Anchor on value (one PMO headcount), test two price points |
| Competitor HRMS bundle | Long sales cycles | Lead with the PMO + audit differentiator and fast setup |
| Customer data in wrong tenant | Trust loss | One deployment per customer; documented isolation review |
| Google Drive/AI feature overpromise | Support load | Label format-only checks clearly; ship OAuth later |

---

## 11. Decisions needed from you

1. **Company/legal entity name and GST details** for invoices.
2. **Domain** (fryday.example.com is a placeholder) and deployment region.
3. **Pricing**: accept the recommended tiers or adjust after interviews?
4. **Payment provider**: Razorpay (India) and/or Stripe (global)?
5. **Code-signing certificate**: buy OV (~$200-300/yr) or EV (~$300-500/yr)?
6. **First 10 target companies** (names) for pilots.

---

## 12. Appendix

### Demo script (10 minutes)
1. Sign in as PMO -> Today -> exception mix -> open Cockpit.
2. Upload a sample Scrum file -> preview -> commit -> show matching queue.
3. Resolve one ambiguous name -> batch becomes processed.
4. Switch to HR -> HR evaluation -> evidence preview.
5. Monthly sign-off -> HR -> PMO -> final.
6. Activity & Logs -> show the audit trail.
7. Backup -> create/download.
8. Login page -> install the app -> show offline mode.

### Pricing calculator
`MRR = customers x plan price`; `gross margin = (MRR - infra - support cost) / MRR`.
Example: 5 Starter + 2 Growth = 5x3,499 + 2x8,999 = ₹35,493/mo (~$425), infra ~$120 -> ~72% margin before founder time.
