import { CircleAlert, CircleCheck, Info } from "lucide-react";
import type { ReactNode } from "react";
import type { Booking, Price } from "./api";
import { Alert, AlertDescription } from "./components/ui/alert";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Skeleton } from "./components/ui/skeleton";
import { money } from "./format";

const NOTICE = {
  error: { Icon: CircleAlert, look: "border-l-destructive [&>svg]:text-destructive" },
  info: { Icon: Info, look: "border-l-ring [&>svg]:text-ring" },
  good: { Icon: CircleCheck, look: "border-l-leaf [&>svg]:text-leaf" },
};

type NoticeProps = {
  kind: keyof typeof NOTICE;
  text: ReactNode;
  action?: string;
  onAction?: () => void;
};

export function Notice({ kind, text, action, onAction }: NoticeProps) {
  const { Icon, look } = NOTICE[kind];
  return (
    <Alert role={kind === "error" ? "alert" : "status"} className={`border-l-4 px-3 py-3 ${look}`}>
      <Icon aria-hidden="true" />
      <AlertDescription className="text-foreground">
        {text}
        {action && (
          <Button variant="outline" size="sm" className="mt-2 block" onClick={onAction}>
            {action}
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

/** One column that holds a page. */
export function Page({ children, width = "max-w-4xl" }: { children: ReactNode; width?: string }) {
  return <div className={`mx-auto grid gap-5 px-4 py-6 sm:py-10 ${width}`}>{children}</div>;
}

export function Loading({ what }: { what: string }) {
  return (
    <Page>
      <p role="status">Loading {what}…</p>
      <Skeleton className="h-24" />
      <Skeleton className="h-24" />
    </Page>
  );
}

export function LoadError({ error, retry }: { error: string; retry: () => void }) {
  return (
    <Page>
      <Notice kind="error" text={error} action="Try again" onAction={retry} />
    </Page>
  );
}

export const STATUS: Record<Booking["status"], { name: string; look: string }> = {
  held: { name: "Awaiting payment", look: "bg-accent text-foreground" },
  paid: { name: "Paid", look: "bg-leaf text-white" },
  expired: { name: "Expired", look: "border-input bg-transparent text-foreground" },
  cancelled: { name: "Cancelled", look: "border-destructive bg-transparent text-destructive" },
};

export function StatusBadge({ status }: { status: Booking["status"] }) {
  return <Badge className={STATUS[status].look}>{STATUS[status].name}</Badge>;
}

export function PriceBreakdown({ price, coupon, paid = false }: { price: Price; coupon: string; paid?: boolean }) {
  const minus = (amount: number) => (amount ? `− ${money(amount)}` : money(0));
  const lines = [
    ["Seats", money(price.gross_poisha)],
    ["Early bird", minus(price.early_bird_poisha)],
    [`Discount${price.discount_name && ` (${price.discount_name})`}`, minus(price.discount_poisha)],
    ["Service fee", money(price.service_fee_poisha)],
    ["VAT", money(price.vat_poisha)],
  ];
  return (
    <div>
      <dl className="grid gap-2 text-sm tabular-nums">
        {lines.map(([name, amount]) => (
          <div key={name} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="whitespace-nowrap">{amount}</dd>
          </div>
        ))}
        <div className="mt-1 flex justify-between gap-4 border-t pt-3 text-lg font-bold">
          <dt>{paid ? "Paid" : "To pay"}</dt>
          <dd className="whitespace-nowrap">{money(price.payable_poisha)}</dd>
        </div>
      </dl>
      {price.coupon_not_used && (
        <p className="mt-2 text-sm text-muted-foreground">
          Coupon {coupon} was not used.{" "}
          {price.discount_name
            ? `${price.discount_name} saves you more, and only one discount applies.`
            : "It is not valid for this order."}
        </p>
      )}
    </div>
  );
}
