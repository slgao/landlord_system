export interface Building {
  id: number;
  name?: string | null;
  street?: string | null;
  house_no?: string | null;
  zip?: string | null;
  city?: string | null;
  notes?: string | null;
  unit_count: number;
}

export interface Property {
  id: number;
  name: string;
  address?: string;
  building_id?: number | null;
  we_label?: string | null;   // Wohnungseigentum unit label, e.g. "WE 3"
  mea?: number | null;        // Miteigentumsanteil
  // Whether this flat is yours. A managed-but-not-owned flat is tracked like
  // any other, but its worth is not your asset, so it stays out of the
  // portfolio value, the equity and the LTV.
  owned?: boolean;
  building_name?: string | null;
  // What the flat is worth now. Equity is value less debt; without this only
  // the purchase price is on file, so equity cannot be computed.
  market_value?: number | null;
  market_value_date?: string | null;
  // The unit's Wohnfläche. Not summed from its apartments: a WG's rooms do not
  // add up to the flat's area, hallway, kitchen and bath belonging to none.
  living_sqm?: number | null;
  plot_sqm?: number | null;            // Grundstücksfläche, for the land share
  comparable_per_sqm?: number | null;  // € per m² for comparable flats nearby
  valuation_note?: string | null;
}

/** One property's worth, and the open data behind it. */
export interface PropertyValuation {
  property_id: number;
  property_name: string;
  address?: string | null;
  we_label?: string | null;
  /** False for a flat you manage but do not own — left out of every total. */
  owned: boolean;
  living_sqm?: number | null;
  plot_sqm?: number | null;
  comparable_per_sqm?: number | null;
  valuation_note?: string | null;
  /** The figure in force: the owner's own if set, else the comparable estimate. */
  value?: number | null;
  basis?: "own" | "comparable" | null;
  value_date?: string | null;
  estimate?: number | null;
  own_value?: number | null;
  per_sqm?: number | null;
  /** Bodenrichtwert — € per m² of land, at `stichtag`. */
  brw?: number | null;
  gfz?: number | null;
  stichtag?: string | null;
  land_per_floor_sqm?: number | null;
  land_share?: number | null;
  land_pct?: number | null;
  /** True whenever the figure is not the owner's own. */
  estimated: boolean;
  /** Fields that must be filled before a value can be worked out at all. */
  missing: string[];
  debt: number;
  equity?: number | null;
  ltv?: number | null;
  bezirk?: string | null;
  ortsteil?: string | null;
  land_fetched_at?: string | null;
  matched_address?: string | null;
}

export interface ValuationOverview {
  as_of: string;
  properties: PropertyValuation[];
  owned_count: number;
  not_owned_count: number;
  totals: {
    value: number; debt: number; equity: number; ltv: number | null;
    estimated: boolean; as_of: string;
  } | null;
  licence: string;
}

export interface LandValue {
  stichtag: string;
  brw: number;
  gfz?: number | null;
  nutzung?: string | null;
  bezirk?: string | null;
  ortsteil?: string | null;
  zone_id?: string | null;
  matched_address?: string | null;
  source?: string | null;
  fetched_at?: string | null;
  ambiguous: boolean;
}

export interface Apartment {
  id: number;
  property_id: number;
  property_name?: string;
  name: string;
  flat?: string;
  // Wohnfläche — what €/m² and any Mietspiegel comparison need.
  size_sqm?: number | null;
}

/** One tenancy in a unit's history — see backend/tenancy_history.py. */
export interface Tenancy {
  contract_id: number;
  tenant_id: number | null;
  tenant_name: string | null;
  start_date: string | null;
  end_date: string | null;
  /** False when the tenancy is marked over but no end date was recorded. */
  end_known: boolean;
  terminated: boolean;
  status: "current" | "past" | "upcoming";
  months: number | null;
  rent_start: number | null;
  nkv_start: number | null;
  rent_end: number | null;
  nkv_end: number | null;
  rent_changes: number;
  kaution_amount: number | null;
  kaution_currency: string;
  kaution_returned: number | null;
  kaution_returned_date: string | null;
  co_tenants: { name: string; in_contract: boolean }[];
  handovers: { kind: string; date: string | null; signed: boolean }[];
  /** Days the unit stood empty before this tenancy; null for the first. */
  gap_days_before: number | null;
}

export interface TenancyHistory {
  apartment: Apartment;
  /** The other rooms of the same WG flat — context, not part of the timeline. */
  siblings: { id: number; name: string; size_sqm: number | null }[];
  tenancies: Tenancy[];
  summary: {
    tenancies: number;
    completed: number;
    upcoming: number;
    undated: number;
    first_start: string | null;
    vacant_since: string | null;
    span_days: number | null;
    let_days: number | null;
    vacant_days: number | null;
    occupancy_pct: number | null;
    longest_gap_days: number | null;
    avg_tenancy_months: number | null;
    rent_first: number | null;
    rent_now: number | null;
  };
}

export interface Tenant {
  id: number;
  name: string;
  email?: string;
  phone?: string;
  gender: string;
  // Contracts running today — started, not ended, not terminated. A contract
  // that starts next month does not count: nobody is renting on it yet.
  active_contracts?: number;
  // One entry per contract running today: which flat, in which property.
  renting?: {
    contract_id: number;
    apartment_name: string;
    property_name: string;
    start_date: string;
    end_date: string | null;
  }[];
}

export interface Contract {
  id: number;
  tenant_id: number;
  tenant_name?: string;
  apartment_id: number;
  apartment_name?: string;
  property_name?: string;
  rent: number;
  currency: string;
  start_date: string;
  end_date?: string;
  kaution_amount?: number;
  kaution_currency: string;
  kaution_paid_date?: string;
  kaution_returned_date?: string;
  kaution_returned_amount?: number;
  terminated: boolean;
  // The utilities portion of `rent`. Kaltmiete = rent − this; null means the
  // split was never recorded, so the rent has to be treated as warm.
  nebenkosten_vorauszahlung?: number | null;
  // 'prepayment': Vorauszahlungen, settled yearly (Abrechnung owed).
  // 'flat': Pauschale / Warmmiete — nothing to settle, no Abrechnung.
  nk_mode?: NkMode;
}

export interface CoTenant {
  id: number;
  contract_id: number;
  name: string;
  gender: string;
  email?: string;
  in_contract: boolean;
}

export interface KautionDeduction {
  id: number;
  contract_id: number;
  date: string;
  amount: number;
  category: string;
  reason?: string;
  // Set when the deduction settles a Nebenkostenabrechnung.
  reference_type?: "nk_settlement" | null;
  reference_id?: number | null;
}

export interface KautionPayment {
  id: number;
  contract_id: number;
  date: string;
  amount: number;
  note?: string;
}

/** One repayment of the deposit. A deposit is often released in two steps —
 *  part after the handover, the rest once the Nebenkostenabrechnung is settled —
 *  so this is a ledger, not a single field on the contract. */
export interface KautionReturn {
  id: number;
  contract_id: number;
  date: string;
  amount: number;
  note?: string;
}

/** One row of GET /contracts/kaution-overview. */
export interface KautionOverviewRow {
  contract_id: number;
  tenant_name: string;
  apartment_name: string;
  property_name: string;
  kaution_amount: number;
  kaution_currency: string;
  kaution_paid_date?: string | null;
  kaution_returned_date?: string | null;
  kaution_returned_amount?: number | null;
  deducted: number;
  paid: number;
  outstanding: number;
  balance: number;
  returned_total: number;
  still_held: number;
  // §551 Abs. 1 BGB: a deposit may be at most three Kaltmieten, measured
  // against the rent the tenancy began at. Null when no rent is on file to
  // measure against; kaution_over_cap is the excess, or null when within.
  kaution_cap?: number | null;
  kaution_over_cap?: number | null;
}

export interface Payment {
  id: number;
  contract_id: number;
  tenant_name?: string;
  apartment_name?: string;
  amount: number;          // EUR value that counts as income
  payment_date: string;
  currency?: string;       // always "EUR" for the counted value
  orig_amount?: number | null;    // foreign tender note, if paid in another currency
  orig_currency?: string | null;
  // 'rent', or money moving because of a Nebenkostenabrechnung: a Nachzahlung
  // from the tenant (positive) or a refund to them (negative).
  kind: PaymentKind;
  settlement_id?: number | null;
}

export type PaymentKind = "rent" | "nk_settlement";

export type NkMode = "prepayment" | "flat";

/** A Nebenkostenabrechnung sent to a tenant. `amount` is signed from your
 *  side: + Nachzahlung the tenant owes, − Guthaben you owe them. Paid/open
 *  are derived from the payments linked to it. */
export interface NKSettlement {
  id: number;
  contract_id: number;
  tenant_name?: string | null;
  apartment_name?: string | null;
  property_name?: string | null;
  period_start: string;
  period_end: string;
  amount: number;
  issued_date?: string | null;
  note?: string | null;
  has_pdf: boolean;
  paid: number;                    // payments + deposit kept back
  paid_from_kaution: number;
  kaution_available: number | null; // still held, when it can be used
  kaution_amount: number | null;    // the agreed deposit
  // Why it can or cannot carry a Nachzahlung: 'held' is the only state that can.
  kaution_status: "held" | "returned" | "unpaid" | "none" | "other_currency";
  kaution_deductions: { id: number; date: string; amount: number }[];
  // What linked payments were tendered in when not EUR, per currency. A note
  // only — `paid` is the EUR figure that counts.
  paid_foreign: { currency: string; amount: number }[];
  bills: BillBrief[];              // provider bills this Abrechnung covers
  open: number;
  // 'overpaid': more came in than was owed (or more went back than was due),
  // so `open` has the opposite sign — something has to go back.
  status: "open" | "partial" | "settled" | "overpaid";
  deadline?: string | null;        // §556 Abs. 3 BGB
  issued_on_time?: boolean | null;
}

/** Everything the NK Settlements page needs, in one request. */
export interface NKOverview {
  settlements: NKSettlement[];
  pending: PendingAbrechnung[];
  unlinked_kaution: UnlinkedKaution[];
  bills: ProviderBill[];
  bill_candidates: TaxExpense[];
}

/** The dashboard's Nebenkosten card. */
export interface NKDashboard {
  pending: PendingAbrechnung[];
  open_settlements: NKSettlement[];
}

/** A Kaution deduction for Nebenkosten that no settlement points at yet. */
export interface UnlinkedKaution {
  id: number;
  contract_id: number;
  tenant_name?: string | null;
  apartment_name?: string | null;
  property_name?: string | null;
  date?: string | null;
  amount: number;
  category?: string | null;
  reason?: string | null;
  candidates: number[];            // open Nachzahlungen of the same tenancy
}

/** A finished year with no Abrechnung recorded for a tenancy yet. */
export interface PendingAbrechnung {
  contract_id: number;
  tenant_name?: string | null;
  apartment_name?: string | null;
  property_name?: string | null;
  year: number;
  period_start: string;
  period_end: string;
  deadline: string;
  days_remaining: number;
  level: "due" | "missed";
  // NK kept from this tenancy's deposit, not yet tied to a settlement.
  deposit_deductions: { id: number; date: string | null; amount: number }[];
}

export interface FlatCost {
  id: number;
  apartment_id: number;
  apartment_name?: string;
  property_name?: string;
  cost_type: string;
  amount: number;
  frequency: string;
  valid_from?: string;
  valid_to?: string;
}

export interface DashboardStats {
  properties: number;
  apartments: number;
  tenants: number;
  contracts: number;   // running today
  upcoming: number;    // signed, start date still ahead
}

export interface ContractAlert {
  tenant_name: string;
  apartment_name: string;
  property_name: string;
  start_date: string;
  end_date: string | null;
  days_remaining: number;   // until the end date, or until the start for "upcoming"
  level: "expired" | "warning" | "upcoming";
}

export interface StromMeter {
  id: number;
  apartment_id: number;
  apartment_name?: string;
  serial_number?: string;
  description?: string;
  scope: string;
}

export interface GasMeter {
  id: number;
  apartment_id: number;
  apartment_name?: string;
  serial_number?: string;
  description?: string;
  z_zahl: number;
  brennwert: number;
  scope: string;
}

export interface WasserMeter {
  id: number;
  apartment_id: number;
  apartment_name?: string;
  serial_number?: string;
  description?: string;
  type: string;
  scope: string;
}

export interface HeizungMeter {
  id: number;
  apartment_id: number;
  apartment_name?: string;
  serial_number?: string;
  description?: string;
  unit_price: number;
  unit_label: string;
  conversion_factor: number;
  scope: string;
}

/** The four kinds of meter the app tracks. */
export type MeterType = "strom" | "gas" | "wasser" | "heizung";

export interface MeterReading {
  id: number;
  meter_type: string;
  meter_id: number;
  reading_date: string;
  reading: number;
  note?: string;
  // The handovers this reading was taken at, e.g. ["Auszug · Zhenwu Wei",
  // "Einzug · Yunkun Rui"]. A same-day changeover reads the meter once and both
  // protocols point at that one reading.
  taken_at?: string[];
}

// ── Übergabeprotokoll ────────────────────────────────────────────────────────

export type ProtocolKind = "move_in" | "move_out";
export type ItemCondition = "ok" | "wear" | "defect";

export interface HandoverProtocol {
  id: number;
  contract_id: number;
  kind: ProtocolKind;
  date: string;
  time?: string | null;
  present_persons?: string | null;
  note?: string | null;
  signed: boolean;
  // Rolled up by the API so the contract page can summarise without
  // fetching every item of every protocol.
  item_count: number;
  defect_count: number;
  defect_cost: number;
  reading_count: number;
}

export interface ProtocolItem {
  id: number;
  protocol_id: number;
  kind: "condition" | "key";
  area?: string | null;
  condition?: ItemCondition | null;
  quantity?: number | null;
  estimated_cost?: number | null;
  note?: string | null;
  sort_order: number;
}

// One meter a given room should be read for. Comes from /meters/for-apartment,
// which resolves the WG rule server-side: the flat's shared meters plus this
// room's own room-scoped ones (a Heizkostenverteiler).
export interface ApartmentMeter {
  meter_type: "strom" | "gas" | "wasser" | "heizung";
  id: number;
  apartment_id: number;
  apartment_name?: string | null;
  serial_number?: string | null;
  description?: string | null;
  scope: string;
  // False when registered on a flatmate's room rather than this one.
  own: boolean;
}

export interface ProtocolReading {
  id: number;
  meter_type: string;
  meter_id: number;
  reading_date: string;
  reading: number;
  note?: string | null;
  serial_number?: string | null;
  description?: string | null;
  // Other handovers sharing this same reading.
  also_at?: string[];
  // True when saving joined an existing reading whose value already matched.
  merged?: boolean;
}

/** Everything the Meter Readings page needs, from GET /meters/overview —
 *  one request instead of six, each of which also re-validated the token. */
export interface MetersOverview {
  apartments: Apartment[];
  readings: MeterReading[];
  strom: StromMeter[];
  gas: GasMeter[];
  wasser: WasserMeter[];
  heizung: HeizungMeter[];
}

export interface Config {
  landlord_name?: string;
  landlord_address?: string;
  landlord_iban?: string;
  landlord_bank?: string;
  landlord_email?: string;
}

export interface PaymentReminder {
  contract_id: number;
  tenant_name: string;
  tenant_email: string;
  apartment_name: string;
  property_name: string;
  currency: string;
  rent: number;
  settled_until: string | null;
  months_due: number;
  amount_due: number;
  balance: number;
  expected_total: number;
  paid_total: number;
  paid_from_deposit: number;     // rent kept from the Kaution, inside paid_total
  current_month_paid: number;
  first_month: string | null;
  last_month: string | null;
  months: { month: string; expected: number; paid: number; balance_after: number }[];
}

/** One row of GET /reports/reminders/history. */
export interface ReminderHistoryRow {
  id: number;
  tenant_name: string;
  apartment_name: string;
  sent_date: string;
  months_due: string;
  amount_due: number;
  channel: string;
  note?: string | null;
}

export interface BillingProfile {
  id: number;
  tenant_id: number;
  label: string;
  created_date?: string;
  data: any;
}

export interface RagCitation {
  law_ref: string | null;
  section: string | null;
  score: number;
}

export interface RagAnswer {
  answer: string;
  citations: RagCitation[];
  latency_ms: number;
  refused: boolean;
}

// Agentic assistant (POST /api/assistant/ask). Unlike RagAnswer this answers
// over the landlord's own portfolio AND the legal corpus; `tools_consulted`
// lists which tools the agent called (R7 transparency), and `thread_id` ties
// follow-up questions to the same conversation (R4 multi-turn).
export interface AssistantAnswer {
  answer: string;
  tools_consulted: string[];
  thread_id: number;
}

// ── Tax module (Anlage V helper) ──────────────────────────────────────────

export interface Mortgage {
  id: number;
  property_id: number;
  label: string | null;
  principal: number;
  interest_rate_pct: number;
  tilgung_rate_pct: number;
  start_date: string;
  note: string | null;
  // End of the Zinsbindung and the rate assumed after it. `follow_up_rate_pct`
  // is what the projection actually used; `follow_up_assumed` says the loan
  // did not supply one and the app's default stood in.
  fixed_until: string | null;
  follow_up_rate_pct: number | null;
  follow_up_assumed: boolean;
}

export interface TaxProfile {
  property_id: number;
  property_name: string;
  tax_relevant: boolean;
  purchase_date: string | null;
  purchase_price: number | null;
  /** Grunderwerbsteuer, Notar, Grundbuch, Makler — needed for the equity. */
  purchase_costs?: number | null;
  building_share_pct: number | null;
  afa_rate_pct: number | null;
  notes: string | null;
  mortgages: Mortgage[];
  afa_annual: number | null;
}

export interface TaxExpense {
  id: number;
  property_id: number;
  property_name: string;
  apartment_id: number | null;
  expense_date: string;
  amount: number;
  // What the row contributes to the year it was fetched for — the §82b share,
  // which differs from `amount` on a spread expense. Absent when no year was
  // asked for, because then there is no year to be a share of.
  share_this_year?: number;
  category: string;
  vendor: string | null;
  note: string | null;
  deductible: number;
  distribute_years: number;
  source_file: string | null;
  // Set on a provider bill (Rechnung) — see ProviderBill.
  utility?: Utility | null;
  period_start?: string | null;
  period_end?: string | null;
  bill_total?: number | null;
  tenant_settled?: boolean;
  has_pdf?: boolean;
}

export type Utility = "strom" | "gas" | "wasser" | "heizung" | "betriebskosten" | "muell" | "sonstige";

/** A provider bill: the supplier's Jahresabrechnung, the water bill, the
 *  Hausgeldabrechnung behind the Betriebskosten. `amount` is what was paid
 *  beyond the Abschläge (negative: a Guthaben). */
export interface ProviderBill {
  id: number;
  property_id: number;
  property_name?: string | null;
  utility: Utility;
  vendor?: string | null;
  period_start?: string | null;
  period_end?: string | null;
  bill_total?: number | null;
  amount: number;
  expense_date: string;
  category: string;
  note?: string | null;
  has_pdf: boolean;
  tenant_settled: boolean;           // your call: fully passed on to the tenants
  settlements: { id: number; tenant_name: string; period_start: string; period_end: string }[];
}

export interface BillBrief {
  id: number;
  utility: Utility;
  vendor?: string | null;
  period_start?: string | null;
  period_end?: string | null;
  bill_total?: number | null;
  amount: number;
  tenant_settled: boolean;
}

export interface NkSplit {
  contract_id: number;
  tenant_name: string;
  apartment_name: string;
  property_id: number;
  property_name: string;
  rent: number;
  nebenkosten_vorauszahlung: number | null;
  kaltmiete: number | null;
  nk_mode: NkMode;
  start_date: string;
  end_date: string | null;
}

/** A one-off expense as the report carries it: what the page lists and what
 *  the Anlage V PDF prints. The whole row lives at /api/tax/expenses — the
 *  report used to repeat all of it, notes and all, for every property. */
export interface TaxReportOneOff {
  id: number;
  category: string;
  vendor: string | null;
  expense_date: string;
  distribute_years: number;
  source_file: string | null;
  share_this_year: number;
}

export interface TaxReportProperty {
  property_id: number;
  property_name: string;
  income: {
    final: number;
    source: "payments" | "estimate" | "override";
    payments_total: number;
    payments_count: number;
    estimate_total: number;
    estimate_rows: { tenant: string; months: number; rent: number; total: number }[];
    override_note: string | null;
    nk_known: boolean;
    umlagen: number | null;
    nk_settlements: number;        // Nachzahlungen − refunds, already inside umlagen
    rent_from_deposit: number;     // rent kept from the Kaution, inside final
    kaltmiete: number | null;
    split_source: "contracts" | "override" | null;
  };
  werbungskosten: {
    afa: { afa: number; complete: boolean; source: "computed" | "override" | "incomplete"; computed_afa?: number; base?: number; annual?: number; months?: number; items?: { label: string; amount: number }[] };
    schuldzinsen: {
      final: number;
      source: "manual" | "computed" | "none" | "override";
      computed: { label: string; interest: number; tilgung: number; balance_end: number; monthly_payment: number }[];
    };
    recurring: { cost_type: string; monthly: number; months: number; total: number; deductible: boolean }[];
    recurring_total: number;
    recurring_computed: number;
    recurring_source: "computed" | "override";
    one_off: TaxReportOneOff[];
    one_off_total: number;
    total: number;
  };
  result: number;
}

export interface TaxReport {
  year: number;
  properties: TaxReportProperty[];
  excluded_properties: string[];
  totals: { income: number; werbungskosten: number; result: number };
}

// ── Financing (Zins/Tilgung development) ─────────────────────────────────────

export interface AmortRow {
  year: number;
  interest: number;      // Zins paid within this year
  tilgung: number;       // principal repaid within this year
  payment: number;       // interest + tilgung — the annuity paid this year
  balance_end: number;   // Restschuld once December is booked
  interest_cum: number;  // both cumulative since the loan started
  tilgung_cum: number;
  months?: number;       // present per loan, absent on merged timelines
}

export interface AmortMortgage {
  id: number;
  property_id: number;
  label: string | null;
  principal: number;
  interest_rate_pct: number;
  tilgung_rate_pct: number;
  start_date: string;
  note: string | null;
  fixed_until: string | null;
  follow_up_rate_pct: number | null;
  follow_up_assumed: boolean;
  schedule: AmortRow[];
  paid_off_year: number;
  interest_lifetime: number;
  // What still has to be refinanced when the fixed rate ends.
  balance_at_reset: number | null;
  balance_now: number;
  interest_since_start: number;
  tilgung_since_start: number;
  monthly_payment: number;
  // The current month alone. The annuity payment is constant, but the share of
  // it that is interest falls every month — that split is what the yearly and
  // since-purchase figures cannot show.
  interest_month: number;
  tilgung_month: number;
}

export interface AmortProperty {
  property_id: number;
  property_name: string;
  apartments: string[];
  market_value: number | null;
  market_value_date: string | null;
  equity: number | null;          // value − debt; null until a value is on file
  next_reset: string | null;      // nearest Zinsbindung end across its loans
  mortgages: AmortMortgage[];
  combined: AmortRow[];
  principal_total: number;
  balance_now: number;
  interest_since_start: number;
  tilgung_since_start: number;
  interest_lifetime: number;
  monthly_payment: number;
  interest_month: number;
  tilgung_month: number;
  paid_off_year: number;
}

export interface Amortization {
  as_of: string;
  properties: AmortProperty[];
  // A portfolio has no single valuation date, so that one field is dropped
  // rather than left in the type for nothing to fill.
  totals: (Omit<AmortProperty, "property_id" | "property_name" | "apartments"
                               | "mortgages" | "market_value_date"> & {
    combined: AmortRow[];
    // Portfolio equity is only reported when every financed property carries a
    // value — a partial sum would understate it while looking authoritative.
    properties_valued: number;
    properties_total: number;
  }) | null;
}

/** One flat's monthly economics. Everything is per month unless named otherwise. */
export interface FlatEconomics {
  property_id: number;
  property_name: string;
  we_label?: string | null;
  owned: boolean;
  living_sqm?: number | null;
  value?: number | null;
  value_estimated?: boolean | null;
  debt: number;
  rent_monthly: number;
  rent_per_sqm?: number | null;
  costs_monthly: number;
  /** Rent paid to the flat's owner — a sublet only; 0 for a flat you own. */
  rent_to_owner_monthly: number;
  instalment_monthly: number;
  /** null when the loan's terms are not on file, so the split is unknowable. */
  interest_monthly?: number | null;
  principal_monthly?: number | null;
  split_known: boolean;
  /** What the account sees: rent less costs less the whole instalment. */
  cashflow_monthly: number;
  /** Rent less costs less interest — the Tilgung is saving, not spending. */
  operating_monthly?: number | null;
  annual_rent: number;
  annual_net: number;
  gross_yield?: number | null;
  net_yield?: number | null;
  kaufpreisfaktor?: number | null;
  equity_return?: number | null;
  rooms: number;
  let_rooms: number;
  vacant_rooms: number;
  occupancy?: number | null;
  arrears: number;
  purchase_date?: string | null;
  /** Null until the Kaufpreis is on file in Tax Setup. */
  purchase: {
    purchase_price: number; purchase_costs: number | null;
    invested_total: number; loans_original: number; equity_invested: number;
    loan_to_price: number | null;
    /** True while the Kaufnebenkosten are blank — the equity then reads low. */
    costs_missing: boolean;
  } | null;
  /** Eigenkapitalrendite on the money put in, from the operating result. */
  equity_return_invested?: number | null;
  /** The same equity, measured against what reaches the account. */
  cash_return_invested?: number | null;
  value_gain?: { gain: number; gain_pct: number } | null;
}

export interface FlatInsights {
  as_of: string;
  flats: FlatEconomics[];
  summary: {
    flats: number; valued_flats: number;
    rent_monthly: number; costs_monthly: number; rent_to_owner_monthly: number;
    instalment_monthly: number;
    interest_monthly: number; principal_monthly: number;
    cashflow_monthly: number; operating_monthly: number;
    split_unknown: number; arrears: number;
    rooms: number; let_rooms: number; occupancy: number | null;
    value: number | null; gross_yield: number | null; net_yield: number | null;
  } | null;
  /** Contradictions in the data worth the landlord's attention. */
  warnings: {
    kind: "mortgage_conflict" | "rent_to_owner_on_owned" | "loan_on_sublet";
    property_id: number; property_name: string;
    /** mortgage_conflict only */
    loan_instalment?: number; mortgage_cost?: number; difference?: number;
    /** the other two */
    amount?: number;
  }[];
  /** The flats rented from an owner and let on. A yield means nothing here. */
  sublets: {
    flats: number;
    rent_monthly: number; rent_to_owner_monthly: number; costs_monthly: number;
    margin_monthly: number; margin_pct: number | null;
    rooms: number; let_rooms: number; vacant_rooms: number; arrears: number;
  } | null;
  not_owned_count: number;
  /** What the owned flats cost to buy, across those with a Kaufpreis on file. */
  purchase: {
    flats: number; purchase_price: number; invested_total: number;
    loans_original: number; equity_invested: number; loan_to_price: number | null;
    equity_return_invested: number | null; cash_return_invested: number | null;
    value_gain: number | null;
    costs_missing: boolean;
  } | null;
}

// One agreed price of a tenancy. The rent of a tenancy is not one number: it
// is raised under §558, stepped under a Staffelmiete, tracked to the index
// under an Indexmiete. Each is a period, so the months before a change keep
// the price that was actually owed.
// Something about a recorded increase worth a second look — never a refusal:
// §559 modernisation, §557a Staffel and §557b index each answer to their own
// paragraph, so the judgement stays with the landlord.
export interface RentCheck {
  code: string;
  paragraph: string;
  message: string;
  over_general: boolean;
}

export interface RentPeriod {
  id: number;
  contract_id: number;
  valid_from: string;
  rent: number;
  nebenkosten_vorauszahlung?: number | null;
  cold_rent: number;
  kind: "initial" | "agreed" | "staffel" | "index" | "modernisation";
  kind_label: string;
  note?: string | null;
  current: boolean;
}
