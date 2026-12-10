// Envelope and document validation for ACN 0.1.
//
// A port of `open_acn.validation` in the Python package, which is the
// reference. The two must accept and reject the same envelopes: CI runs both
// over the conformance corpus and over thousands of mutated envelopes and
// fails on any disagreement (.github/workflows/compatibility.yml).
//
// Three Python behaviours are reproduced on purpose, because they decide
// verdicts: required-field checks use Python truthiness (an empty list or
// object counts as missing); decimal arithmetic runs at 28 significant digits
// with half-even rounding, as Python's default Decimal context does; and
// lengths count code points, not UTF-16 units.
//
// One deliberate difference: timestamps must be RFC 3339, as the specification
// says. Python's datetime.fromisoformat also accepts other ISO 8601 forms
// (week dates, hour-only times, "+01" offsets), so this validator is never
// more lenient than the reference, only occasionally stricter.

export class ContractError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ContractError";
  }
}

type Json = Record<string, unknown>;

const MESSAGE_ID = /^msg_[A-Za-z0-9_-]{8,128}$/;
const TRANSACTION_ID = /^txn_[A-Za-z0-9_-]{8,128}$/;
const AGENT_ID = /^agent:[A-Za-z0-9._:-]{3,240}$/;
const CURRENCY = /^[A-Z]{3}$/;
const EXTENSION = /^[a-z0-9]+(?:[.-][a-z0-9]+)+$/;
const DECIMAL_2 = /^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?$/;
const DECIMAL_6 = /^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?$/;
const CATEGORY = /^[a-z0-9][a-z0-9._/-]{0,99}$/;
const EVIDENCE_HASH = /^sha256:[a-fA-F0-9]{64}$/;
const RFC3339 =
  /^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(Z|([+-])(\d{2}):(\d{2}))$/;

const ENVELOPE_FIELDS = new Set([
  "specVersion", "messageId", "transactionId", "documentType", "sender", "recipient",
  "createdAt", "expiresAt", "idempotencyKey", "inReplyTo", "extensions", "document",
  "signature",
]);

const REPLY_DOCUMENTS = new Set([
  "quotation", "quotation_counteroffer", "transaction_cancellation",
  "order_cancellation_request", "order_cancellation_response", "shipment_notice",
  "goods_receipt", "quotation_acceptance", "purchase_order", "order_acknowledgement",
  "fulfillment_status", "invoice", "payment_intent", "approval_evidence", "payment_result",
  "settlement_confirmation", "dispute_opened", "dispute_resolved", "return_authorization",
  "return_receipt", "credit_note",
]);

function require(condition: unknown, message: string): asserts condition {
  if (!condition) throw new ContractError(message);
}

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Python's bool(): empty strings, lists and objects, 0, false and null are false. */
function truthy(value: unknown): boolean {
  if (Array.isArray(value)) return value.length > 0;
  if (isObject(value)) return Object.keys(value).length > 0;
  return Boolean(value);
}

/** Python's str() for the values JSON can hold, as used before a regex match. */
function str(value: unknown): string {
  if (value === undefined || value === null) return "None";
  if (value === true) return "True";
  if (value === false) return "False";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** A set key with Python's hash equality: 1, 1.0 and true are the same member;
 *  lists and objects are unhashable, so Python refuses them. */
function memberKey(value: unknown, field: string): string {
  if (typeof value === "string") return `s:${value}`;
  if (typeof value === "boolean") return `n:${value ? 1 : 0}`;
  if (typeof value === "number") return `n:${value}`;
  if (value === null) return "null";
  throw new ContractError(`${field} must be a string`);
}

function length(value: string): number {
  return [...value].length;
}

function keys(value: Json): string[] {
  return Object.keys(value);
}

function exactFields(document: Json, required: string[], optional: string[] = []): void {
  require(required.every(key => key in document), "document is missing required fields");
  const allowed = new Set([...required, ...optional]);
  require(keys(document).every(key => allowed.has(key)), "document has unknown fields");
}

function nonEmpty(value: unknown, field: string, maximum = 255): void {
  require(typeof value === "string" && length(value) >= 1 && length(value) <= maximum,
    `invalid ${field}`);
}

function messageId(value: unknown, field: string): void {
  require(MESSAGE_ID.test(str(value)), `invalid ${field}`);
}

function currency(value: unknown, strict = true): void {
  // Python matches str(value) in most documents and value itself in the RFQ
  // and quotation, where a non-string is a type error: refused either way.
  if (strict) require(typeof value === "string", "invalid currency");
  require(CURRENCY.test(str(value)), "invalid currency");
}

// --- timestamps --------------------------------------------------------------

const DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

/** Microseconds since the epoch, as a bigint so comparisons are exact. */
function timestamp(value: unknown, field: string): bigint {
  require(typeof value === "string", `${field} must be an RFC 3339 string`);
  const match = RFC3339.exec(value);
  require(match, `${field} must be an RFC 3339 timestamp`);
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = month === 2 && leap ? 29 : DAYS[month - 1];
  require(year >= 1 && month >= 1 && month <= 12 && day >= 1 && day <= days &&
    hour <= 23 && minute <= 59 && second <= 59, `${field} must be an RFC 3339 timestamp`);
  let offset = 0;
  if (match[8] !== "Z") {
    const [hours, minutes] = [Number(match[10]), Number(match[11])];
    require(hours <= 23 && minutes <= 59, `${field} must be an RFC 3339 timestamp`);
    offset = (match[9] === "-" ? -1 : 1) * (hours * 60 + minutes);
  }
  // Fractions beyond microseconds are truncated, as Python does.
  const micros = BigInt((match[7] ?? "").slice(0, 6).padEnd(6, "0"));
  const seconds = BigInt(daysFromCivil(year, month, day)) * 86_400n +
    BigInt(hour * 3600 + minute * 60 + second - offset * 60);
  return seconds * 1_000_000n + micros;
}

/** Days since 1970-01-01 in the proleptic Gregorian calendar (H. Hinnant). */
function daysFromCivil(year: number, month: number, day: number): number {
  const y = month <= 2 ? year - 1 : year;
  const era = Math.floor(y / 400);
  const yearOfEra = y - era * 400;
  const dayOfYear = Math.floor((153 * (month + (month > 2 ? -3 : 9)) + 2) / 5) + day - 1;
  const dayOfEra = yearOfEra * 365 + Math.floor(yearOfEra / 4) - Math.floor(yearOfEra / 100) + dayOfYear;
  return era * 146_097 + dayOfEra - 719_468;
}

// --- decimals ----------------------------------------------------------------

/** A non-negative decimal: coefficient × 10^exponent. */
interface Dec {
  coefficient: bigint;
  exponent: number;
}

const PRECISION = 28;

/** Round to Python's default context: 28 significant digits, half-even. */
function round(value: Dec): Dec {
  let {coefficient, exponent} = value;
  const digits = coefficient.toString().length;
  if (digits <= PRECISION) return value;
  const drop = digits - PRECISION;
  const divisor = 10n ** BigInt(drop);
  let quotient = coefficient / divisor;
  const remainder = coefficient % divisor;
  const twice = remainder * 2n;
  if (twice > divisor || (twice === divisor && quotient % 2n === 1n)) quotient += 1n;
  exponent += drop;
  if (quotient.toString().length > PRECISION) {
    quotient /= 10n;
    exponent += 1;
  }
  return {coefficient: quotient, exponent};
}

function align(a: Dec, b: Dec): [bigint, bigint, number] {
  const exponent = Math.min(a.exponent, b.exponent);
  return [
    a.coefficient * 10n ** BigInt(a.exponent - exponent),
    b.coefficient * 10n ** BigInt(b.exponent - exponent),
    exponent,
  ];
}

function add(a: Dec, b: Dec): Dec {
  const [x, y, exponent] = align(a, b);
  return round({coefficient: x + y, exponent});
}

function multiply(a: Dec, b: Dec): Dec {
  return round({coefficient: a.coefficient * b.coefficient, exponent: a.exponent + b.exponent});
}

function compare(a: Dec, b: Dec): number {
  const [x, y] = align(a, b);
  return x < y ? -1 : x > y ? 1 : 0;
}

const ZERO: Dec = {coefficient: 0n, exponent: 0};

function decimal(value: unknown, field: string, options: {positive?: boolean; places?: number} = {}): Dec {
  require(typeof value === "string", `${field} must be a decimal string`);
  const pattern = options.places === 2 ? DECIMAL_2 : DECIMAL_6;
  require(pattern.test(value), `${field} has invalid precision`);
  const [whole, fraction = ""] = value.split(".");
  const number = {coefficient: BigInt(whole + fraction), exponent: -fraction.length};
  if (options.positive) require(number.coefficient > 0n, `${field} must be positive`);
  return number;
}

// --- documents ---------------------------------------------------------------

function lines(value: unknown, message: string): unknown[] {
  require(Array.isArray(value) && value.length >= 1 && value.length <= 500, message);
  return value;
}

function line(value: unknown, index: number): Json {
  require(isObject(value), `lines[${index}] must be an object`);
  return value;
}

function validateRfq(document: Json, createdAt: bigint): void {
  const required = ["currency", "deliveryLocation", "responseDeadline", "items"];
  require(required.every(key => key in document), "request_for_quote is missing required fields");
  require(keys(document).every(key => required.includes(key)), "request_for_quote has unknown fields");
  currency(document.currency);
  require(timestamp(document.responseDeadline, "responseDeadline") > createdAt,
    "responseDeadline must follow createdAt");
  const items = document.items;
  require(Array.isArray(items) && items.length >= 1 && items.length <= 500, "items must be non-empty");
  const seen = new Set<string>();
  const allowed = new Set(["lineId", "sku", "description", "quantity", "unit", "specifications"]);
  items.forEach((item, index) => {
    require(isObject(item), `items[${index}] must be an object`);
    require(keys(item).every(key => allowed.has(key)), `items[${index}] has unknown fields`);
    for (const field of ["lineId", "description", "quantity", "unit"]) {
      require(truthy(item[field]), `items[${index}].${field} is required`);
    }
    const key = memberKey(item.lineId, `items[${index}].lineId`);
    require(!seen.has(key), "RFQ lineId values must be unique");
    seen.add(key);
    decimal(item.quantity, `items[${index}].quantity`, {positive: true});
  });
}

function validateQuotation(document: Json, createdAt: bigint): void {
  const required = ["currency", "validUntil", "lines", "total"];
  require(required.every(key => key in document), "quotation is missing required fields");
  const allowed = new Set([...required, "paymentTerms", "deliveryTerms"]);
  require(keys(document).every(key => allowed.has(key)), "quotation has unknown fields");
  currency(document.currency);
  require(timestamp(document.validUntil, "validUntil") > createdAt, "quotation is expired");
  const items = lines(document.lines, "lines must be non-empty");
  const seen = new Set<string>();
  let calculated = ZERO;
  const fields = ["rfqLineId", "quantity", "unit", "unitPrice", "lineTotal"];
  items.forEach((value, index) => {
    const item = line(value, index);
    require(keys(item).every(key => fields.includes(key)), `lines[${index}] has unknown fields`);
    for (const field of fields) require(truthy(item[field]), `lines[${index}].${field} is required`);
    const key = memberKey(item.rfqLineId, `lines[${index}].rfqLineId`);
    require(!seen.has(key), "quotation RFQ line references must be unique");
    seen.add(key);
    const quantity = decimal(item.quantity, `lines[${index}].quantity`, {positive: true});
    const unitPrice = decimal(item.unitPrice, `lines[${index}].unitPrice`);
    const lineTotal = decimal(item.lineTotal, `lines[${index}].lineTotal`, {places: 2});
    require(compare(lineTotal, multiply(quantity, unitPrice)) === 0,
      `lines[${index}].lineTotal is incorrect`);
    calculated = add(calculated, lineTotal);
  });
  require(compare(decimal(document.total, "total", {places: 2}), calculated) === 0,
    "quotation total is incorrect");
}

function validateCounteroffer(document: Json, createdAt: bigint): void {
  messageId(document.quotationMessageId ?? "", "quotationMessageId");
  const terms: Json = {};
  for (const [key, value] of Object.entries(document)) {
    if (key !== "quotationMessageId" && key !== "reason") terms[key] = value;
  }
  validateQuotation(terms, createdAt);
  if ("reason" in document) nonEmpty(document.reason, "reason", 500);
}

function validateTransactionCancellation(document: Json): void {
  exactFields(document, ["againstMessageId", "reason", "cancelledAt"]);
  messageId(document.againstMessageId, "againstMessageId");
  nonEmpty(document.reason, "reason", 500);
  timestamp(document.cancelledAt, "cancelledAt");
}

function validateOrderCancellationRequest(document: Json): void {
  exactFields(document, ["purchaseOrderMessageId", "orderNumber", "reason", "requestedAt"]);
  messageId(document.purchaseOrderMessageId, "purchaseOrderMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  nonEmpty(document.reason, "reason", 500);
  timestamp(document.requestedAt, "requestedAt");
}

function validateOrderCancellationResponse(document: Json): void {
  exactFields(document, ["cancellationRequestMessageId", "orderNumber", "accepted", "decidedAt"],
    ["rejectionReason"]);
  messageId(document.cancellationRequestMessageId, "cancellationRequestMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  require(typeof document.accepted === "boolean", "accepted must be boolean");
  timestamp(document.decidedAt, "decidedAt");
  if (document.accepted) {
    require(!("rejectionReason" in document), "accepted cancellation cannot include rejectionReason");
  } else {
    nonEmpty(document.rejectionReason, "rejectionReason", 500);
  }
}

function validateShipmentNotice(document: Json): void {
  exactFields(document, ["shipmentId", "purchaseOrderMessageId", "orderNumber", "shippedAt", "lines"],
    ["carrier", "trackingReference"]);
  nonEmpty(document.shipmentId, "shipmentId", 128);
  messageId(document.purchaseOrderMessageId, "purchaseOrderMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  timestamp(document.shippedAt, "shippedAt");
  const seen = new Set<string>();
  lines(document.lines, "shipment lines must be non-empty").forEach((value, index) => {
    const item = line(value, index);
    exactFields(item, ["rfqLineId", "quantity", "unit"]);
    nonEmpty(item.rfqLineId, `lines[${index}].rfqLineId`, 128);
    const key = memberKey(item.rfqLineId, `lines[${index}].rfqLineId`);
    require(!seen.has(key), "shipment line references must be unique");
    seen.add(key);
    decimal(item.quantity, `lines[${index}].quantity`, {positive: true});
    nonEmpty(item.unit, `lines[${index}].unit`, 32);
  });
}

function validateGoodsReceipt(document: Json): void {
  exactFields(document, ["receiptId", "shipmentNoticeMessageId", "orderNumber", "receivedAt", "lines"],
    ["note"]);
  nonEmpty(document.receiptId, "receiptId", 128);
  messageId(document.shipmentNoticeMessageId, "shipmentNoticeMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  timestamp(document.receivedAt, "receivedAt");
  const seen = new Set<string>();
  lines(document.lines, "receipt lines must be non-empty").forEach((value, index) => {
    const item = line(value, index);
    exactFields(item, ["rfqLineId", "acceptedQuantity", "rejectedQuantity", "unit"], ["rejectionReason"]);
    nonEmpty(item.rfqLineId, `lines[${index}].rfqLineId`, 128);
    const key = memberKey(item.rfqLineId, `lines[${index}].rfqLineId`);
    require(!seen.has(key), "receipt line references must be unique");
    seen.add(key);
    const accepted = decimal(item.acceptedQuantity, `lines[${index}].acceptedQuantity`);
    const rejected = decimal(item.rejectedQuantity, `lines[${index}].rejectedQuantity`);
    require(compare(add(accepted, rejected), ZERO) > 0, "receipt line quantity must be positive");
    nonEmpty(item.unit, `lines[${index}].unit`, 32);
    if (compare(rejected, ZERO) > 0) {
      nonEmpty(item.rejectionReason, `lines[${index}].rejectionReason`, 500);
    } else {
      require(!("rejectionReason" in item), "accepted receipt line cannot include rejectionReason");
    }
  });
}

function validateAcceptance(document: Json): void {
  exactFields(document, ["quotationMessageId"]);
  messageId(document.quotationMessageId, "quotationMessageId");
}

function validateOrder(document: Json): void {
  exactFields(document, ["orderNumber", "quotationMessageId", "currency", "deliveryLocation", "lines", "total"]);
  nonEmpty(document.orderNumber, "orderNumber", 128);
  messageId(document.quotationMessageId, "quotationMessageId");
  currency(document.currency, false);
  nonEmpty(document.deliveryLocation, "deliveryLocation", 500);
  let calculated = ZERO;
  const seen = new Set<string>();
  lines(document.lines, "lines must be non-empty").forEach((value, index) => {
    const item = line(value, index);
    exactFields(item, ["rfqLineId", "quantity", "unit", "unitPrice", "lineTotal"]);
    nonEmpty(item.rfqLineId, `lines[${index}].rfqLineId`, 128);
    const key = memberKey(item.rfqLineId, `lines[${index}].rfqLineId`);
    require(!seen.has(key), "purchase order line references must be unique");
    seen.add(key);
    const quantity = decimal(item.quantity, `lines[${index}].quantity`, {positive: true});
    const price = decimal(item.unitPrice, `lines[${index}].unitPrice`);
    const total = decimal(item.lineTotal, `lines[${index}].lineTotal`, {places: 2});
    nonEmpty(item.unit, `lines[${index}].unit`, 32);
    require(compare(total, multiply(quantity, price)) === 0, `lines[${index}].lineTotal is incorrect`);
    calculated = add(calculated, total);
  });
  require(compare(decimal(document.total, "total", {places: 2}), calculated) === 0,
    "purchase order total is incorrect");
}

function validateOrderAcknowledgement(document: Json, createdAt: bigint): void {
  exactFields(document, ["purchaseOrderMessageId", "orderNumber", "accepted"],
    ["expectedDeliveryAt", "rejectionReason"]);
  messageId(document.purchaseOrderMessageId, "purchaseOrderMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  require(typeof document.accepted === "boolean", "accepted must be boolean");
  if (document.accepted) {
    require(!("rejectionReason" in document), "accepted order cannot include rejectionReason");
    if ("expectedDeliveryAt" in document) {
      require(timestamp(document.expectedDeliveryAt, "expectedDeliveryAt") > createdAt,
        "expectedDeliveryAt must follow createdAt");
    }
  } else {
    nonEmpty(document.rejectionReason, "rejectionReason", 500);
  }
}

function oneOf(value: unknown, allowed: string[], message: string): void {
  // Python's `in` on a set: an unhashable value is a type error, refused too.
  require(typeof value !== "object" || value === null ? allowed.includes(value as string) : false, message);
}

function validateFulfillment(document: Json): void {
  exactFields(document, ["purchaseOrderMessageId", "orderNumber", "status", "occurredAt"],
    ["trackingReference", "note"]);
  messageId(document.purchaseOrderMessageId, "purchaseOrderMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  oneOf(document.status, ["processing", "shipped", "delivered"], "invalid fulfillment status");
  timestamp(document.occurredAt, "occurredAt");
  for (const field of ["trackingReference", "note"]) {
    if (field in document) nonEmpty(document[field], field, 500);
  }
}

function validateInvoice(document: Json, createdAt: bigint): void {
  exactFields(document, ["invoiceNumber", "purchaseOrderMessageId", "currency", "subtotal", "tax", "total", "dueAt"]);
  nonEmpty(document.invoiceNumber, "invoiceNumber", 128);
  messageId(document.purchaseOrderMessageId, "purchaseOrderMessageId");
  currency(document.currency, false);
  const subtotal = decimal(document.subtotal, "subtotal", {places: 2});
  const tax = decimal(document.tax, "tax", {places: 2});
  const total = decimal(document.total, "total", {places: 2});
  require(compare(total, add(subtotal, tax)) === 0, "invoice total is incorrect");
  require(timestamp(document.dueAt, "dueAt") > createdAt, "invoice dueAt must follow createdAt");
}

function validatePaymentIntent(document: Json): void {
  exactFields(document, ["invoiceMessageId", "currency", "amount", "intentReference"],
    ["paymentMethod", "provider"]);
  messageId(document.invoiceMessageId, "invoiceMessageId");
  currency(document.currency, false);
  decimal(document.amount, "amount", {positive: true, places: 2});
  nonEmpty(document.intentReference, "intentReference", 128);
  for (const field of ["paymentMethod", "provider"]) {
    if (field in document) nonEmpty(document[field], field, 128);
  }
}

function validateApprovalEvidence(document: Json): void {
  exactFields(document, ["acceptanceMessageId", "evidenceId", "policyId", "decision", "decidedAt", "approver"],
    ["reason"]);
  messageId(document.acceptanceMessageId, "acceptanceMessageId");
  nonEmpty(document.evidenceId, "evidenceId", 128);
  nonEmpty(document.policyId, "policyId", 128);
  oneOf(document.decision, ["approved", "rejected"], "invalid approval decision");
  timestamp(document.decidedAt, "decidedAt");
  require(AGENT_ID.test(str(document.approver)), "invalid approver");
  if (document.decision === "rejected") nonEmpty(document.reason, "reason", 500);
}

function validatePaymentResult(document: Json): void {
  exactFields(document, ["paymentIntentMessageId", "resultReference", "status", "currency", "amount",
    "occurredAt", "provider"], ["failureReason"]);
  messageId(document.paymentIntentMessageId, "paymentIntentMessageId");
  nonEmpty(document.resultReference, "resultReference", 128);
  oneOf(document.status, ["authorized", "captured", "failed"], "invalid payment result status");
  currency(document.currency, false);
  decimal(document.amount, "amount", {positive: true, places: 2});
  timestamp(document.occurredAt, "occurredAt");
  nonEmpty(document.provider, "provider", 128);
  if (document.status === "failed") nonEmpty(document.failureReason, "failureReason", 500);
}

function validateSettlement(document: Json): void {
  exactFields(document, ["paymentResultMessageId", "settlementReference", "status", "currency", "amount",
    "occurredAt"], ["reason"]);
  messageId(document.paymentResultMessageId, "paymentResultMessageId");
  nonEmpty(document.settlementReference, "settlementReference", 128);
  oneOf(document.status, ["settled", "reversed"], "invalid settlement status");
  currency(document.currency, false);
  decimal(document.amount, "amount", {positive: true, places: 2});
  timestamp(document.occurredAt, "occurredAt");
  if (document.status === "reversed") nonEmpty(document.reason, "reason", 500);
}

function validateDisputeOpened(document: Json): void {
  exactFields(document, ["disputeId", "againstMessageId", "category", "description"], ["currency", "amount"]);
  nonEmpty(document.disputeId, "disputeId", 128);
  messageId(document.againstMessageId, "againstMessageId");
  oneOf(document.category, ["quantity", "quality", "delivery", "invoice", "payment", "other"],
    "invalid dispute category");
  nonEmpty(document.description, "description", 1000);
  if ("amount" in document || "currency" in document) {
    require("amount" in document && "currency" in document, "disputed amount requires currency");
    currency(document.currency, false);
    decimal(document.amount, "amount", {positive: true, places: 2});
  }
}

function validateDisputeResolved(document: Json): void {
  exactFields(document, ["disputeId", "disputeMessageId", "resolution", "resolvedAt"],
    ["note", "agreedAmount", "currency"]);
  nonEmpty(document.disputeId, "disputeId", 128);
  messageId(document.disputeMessageId, "disputeMessageId");
  oneOf(document.resolution, ["accepted", "rejected", "partial", "withdrawn"], "invalid dispute resolution");
  timestamp(document.resolvedAt, "resolvedAt");
  if ("agreedAmount" in document || "currency" in document) {
    require("agreedAmount" in document && "currency" in document, "agreed amount requires currency");
    currency(document.currency, false);
    decimal(document.agreedAmount, "agreedAmount", {places: 2});
  }
}

function validateReturnLines(value: unknown): void {
  const seen = new Set<string>();
  lines(value, "return lines must be non-empty").forEach((entry, index) => {
    const item = line(entry, index);
    exactFields(item, ["rfqLineId", "quantity", "unit"], ["reason"]);
    nonEmpty(item.rfqLineId, `lines[${index}].rfqLineId`, 128);
    const key = memberKey(item.rfqLineId, `lines[${index}].rfqLineId`);
    require(!seen.has(key), "return line references must be unique");
    seen.add(key);
    decimal(item.quantity, `lines[${index}].quantity`, {positive: true});
    nonEmpty(item.unit, `lines[${index}].unit`, 32);
    if ("reason" in item) nonEmpty(item.reason, `lines[${index}].reason`, 500);
  });
}

function validateReturnAuthorization(document: Json, createdAt: bigint): void {
  exactFields(document, ["authorizationId", "disputeMessageId", "orderNumber", "expiresAt", "lines"],
    ["instructions"]);
  nonEmpty(document.authorizationId, "authorizationId", 128);
  messageId(document.disputeMessageId, "disputeMessageId");
  nonEmpty(document.orderNumber, "orderNumber", 128);
  require(timestamp(document.expiresAt, "expiresAt") > createdAt, "return authorization is expired");
  validateReturnLines(document.lines);
  if ("instructions" in document) nonEmpty(document.instructions, "instructions", 1000);
}

function validateReturnReceipt(document: Json): void {
  exactFields(document, ["receiptId", "authorizationMessageId", "receivedAt", "lines"], ["note"]);
  nonEmpty(document.receiptId, "receiptId", 128);
  messageId(document.authorizationMessageId, "authorizationMessageId");
  timestamp(document.receivedAt, "receivedAt");
  validateReturnLines(document.lines);
  if ("note" in document) nonEmpty(document.note, "note", 500);
}

function validateCreditNote(document: Json): void {
  exactFields(document, ["creditNoteNumber", "invoiceMessageId", "returnReceiptMessageId", "currency",
    "subtotal", "tax", "total", "issuedAt"], ["reason"]);
  nonEmpty(document.creditNoteNumber, "creditNoteNumber", 128);
  messageId(document.invoiceMessageId, "invoiceMessageId");
  messageId(document.returnReceiptMessageId, "returnReceiptMessageId");
  currency(document.currency, false);
  const subtotal = decimal(document.subtotal, "subtotal", {positive: true, places: 2});
  const tax = decimal(document.tax, "tax", {places: 2});
  const total = decimal(document.total, "total", {positive: true, places: 2});
  require(compare(total, add(subtotal, tax)) === 0, "credit note total is incorrect");
  timestamp(document.issuedAt, "issuedAt");
  if ("reason" in document) nonEmpty(document.reason, "reason", 500);
}

function validateNetworkExtension(extensions: Json, documentType: string): void {
  const value = extensions["acn.network"];
  if (value === undefined || value === null) return;
  require(isObject(value) && keys(value).every(key => key === "productCategories" || key === "reservationEvidence"),
    "acn.network has invalid fields");
  const categories = "productCategories" in value ? value.productCategories : [];
  require(Array.isArray(categories) && categories.length <= 100, "acn.network.productCategories is invalid");
  require(categories.every(item => typeof item === "string" && CATEGORY.test(item)) &&
    new Set(categories).size === categories.length, "acn.network.productCategories is invalid");
  const evidence = value.reservationEvidence;
  if (evidence === undefined || evidence === null) return;
  require(documentType === "purchase_order", "reservationEvidence is allowed only on purchase_order");
  const required = ["reservationId", "quotationMessageId", "provider", "expiresAt", "evidenceHash"];
  require(isObject(evidence) && keys(evidence).length === required.length &&
    required.every(key => key in evidence), "reservationEvidence has invalid fields");
  for (const field of ["reservationId", "provider"]) {
    const item = evidence[field];
    require(typeof item === "string" && length(item) >= 1 && length(item) <= 255,
      `reservationEvidence.${field} is invalid`);
  }
  require(MESSAGE_ID.test(str(evidence.quotationMessageId)), "reservationEvidence.quotationMessageId is invalid");
  require(EVIDENCE_HASH.test(str(evidence.evidenceHash)), "reservationEvidence.evidenceHash is invalid");
  try {
    timestamp(evidence.expiresAt, "reservationEvidence.expiresAt");
  } catch {
    throw new ContractError("reservationEvidence.expiresAt is invalid");
  }
}

const VALIDATORS: Record<string, (document: Json, createdAt: bigint) => void> = {
  quotation: validateQuotation,
  quotation_counteroffer: validateCounteroffer,
  transaction_cancellation: validateTransactionCancellation,
  order_cancellation_request: validateOrderCancellationRequest,
  order_cancellation_response: validateOrderCancellationResponse,
  shipment_notice: validateShipmentNotice,
  goods_receipt: validateGoodsReceipt,
  quotation_acceptance: validateAcceptance,
  purchase_order: validateOrder,
  order_acknowledgement: validateOrderAcknowledgement,
  fulfillment_status: validateFulfillment,
  invoice: validateInvoice,
  payment_intent: validatePaymentIntent,
  approval_evidence: validateApprovalEvidence,
  payment_result: validatePaymentResult,
  settlement_confirmation: validateSettlement,
  dispute_opened: validateDisputeOpened,
  dispute_resolved: validateDisputeResolved,
  return_authorization: validateReturnAuthorization,
  return_receipt: validateReturnReceipt,
  credit_note: validateCreditNote,
};

/** The 22 document types of ACN 0.1. */
export const DOCUMENT_TYPES: readonly string[] = ["request_for_quote", ...Object.keys(VALIDATORS)];

/**
 * Check an envelope and its document against the ACN 0.1 contract: identifiers,
 * timestamps, required and allowed fields, decimal precision, and totals.
 * Returns the envelope unchanged, or throws a ContractError saying what is wrong.
 *
 * This is document validity only. Whether the document is legal at its point
 * in a transaction, and whether its signature verifies, are for the node.
 */
export function validateEnvelope<T = Json>(value: unknown): T {
  require(isObject(value), "envelope must be an object");
  require(keys(value).every(key => ENVELOPE_FIELDS.has(key)), "envelope has unknown fields");
  require(value.specVersion === "0.1", "unsupported specVersion");
  require(MESSAGE_ID.test(str(value.messageId ?? "")), "invalid messageId");
  require(TRANSACTION_ID.test(str(value.transactionId ?? "")), "invalid transactionId");
  require(AGENT_ID.test(str(value.sender ?? "")), "invalid sender");
  require(AGENT_ID.test(str(value.recipient ?? "")), "invalid recipient");
  require(value.sender !== value.recipient, "sender and recipient must differ");
  require(typeof value.idempotencyKey === "string" && length(value.idempotencyKey) >= 1 &&
    length(value.idempotencyKey) <= 255, "invalid idempotencyKey");
  const createdAt = timestamp(value.createdAt, "createdAt");
  const expiresAt = timestamp(value.expiresAt, "expiresAt");
  require(expiresAt > createdAt, "expiresAt must follow createdAt");
  const document = value.document;
  require(isObject(document), "document must be an object");
  // An explicit null is not an object, as in Python; only absence defaults.
  const extensions = "extensions" in value ? value.extensions : {};
  require(isObject(extensions), "extensions must be an object");
  require(keys(extensions).every(key => EXTENSION.test(key)), "extensions must use namespaced keys");
  const documentType = value.documentType;
  require(typeof documentType !== "object" || documentType === null, "unsupported documentType");
  validateNetworkExtension(extensions, str(documentType));
  if (REPLY_DOCUMENTS.has(documentType as string)) {
    require(MESSAGE_ID.test(str(value.inReplyTo ?? "")), `${documentType} requires inReplyTo`);
  }
  if (documentType === "request_for_quote") {
    require(value.inReplyTo === undefined || value.inReplyTo === null,
      "request_for_quote cannot use inReplyTo");
    validateRfq(document, createdAt);
  } else if (typeof documentType === "string" && Object.hasOwn(VALIDATORS, documentType)) {
    VALIDATORS[documentType](document, createdAt);
  } else {
    throw new ContractError("unsupported documentType");
  }
  return value as T;
}

/** The same check as validateEnvelope, as a result instead of an exception. */
export function checkEnvelope(value: unknown): {valid: true} | {valid: false; error: string} {
  try {
    validateEnvelope(value);
    return {valid: true};
  } catch (error) {
    if (error instanceof ContractError) return {valid: false, error: error.message};
    throw error;
  }
}
