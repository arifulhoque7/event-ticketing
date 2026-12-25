import type { ReactNode } from "react";
import type { Price } from "./api";
import { money } from "./format";

type NoticeProps = {
  kind: "error" | "info" | "good";
  text: ReactNode;
  action?: string;
  onAction?: () => void;
};

const ICONS = { error: "!", info: "i", good: "✓" };

export function Notice({ kind, text, action, onAction }: NoticeProps) {
  return (
    <div className={`notice ${kind}`} role={kind === "error" ? "alert" : "status"}>
      <span className="notice-icon" aria-hidden="true">
        {ICONS[kind]}
      </span>
      <div>{text}</div>
      {action && (
        <button className="plain" onClick={onAction}>
          {action}
        </button>
      )}
    </div>
  );
}

export function PriceBreakdown({ price, coupon, paid = false }: { price: Price; coupon: string; paid?: boolean }) {
  const minus = (amount: number) => (amount ? `− ${money(amount)}` : money(0));
  return (
    <>
      <dl className="price">
        <div>
          <dt>Seats</dt>
          <dd>{money(price.gross_poisha)}</dd>
        </div>
        <div>
          <dt>Early bird</dt>
          <dd>{minus(price.early_bird_poisha)}</dd>
        </div>
        <div>
          <dt>Discount{price.discount_name && ` (${price.discount_name})`}</dt>
          <dd>{minus(price.discount_poisha)}</dd>
        </div>
        <div>
          <dt>Service fee</dt>
          <dd>{money(price.service_fee_poisha)}</dd>
        </div>
        <div>
          <dt>VAT</dt>
          <dd>{money(price.vat_poisha)}</dd>
        </div>
        <div className="total">
          <dt>{paid ? "Paid" : "To pay"}</dt>
          <dd>{money(price.payable_poisha)}</dd>
        </div>
      </dl>
      {price.coupon_not_used && (
        <p className="hint">
          Coupon {coupon} was not used.{" "}
          {price.discount_name
            ? `${price.discount_name} saves you more, and only one discount applies.`
            : "It is not valid for this order."}
        </p>
      )}
    </>
  );
}
