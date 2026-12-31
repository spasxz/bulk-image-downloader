import Link from "next/link";
import { buttonClass } from "@/lib/button";

export default function NotFound() {
  return (
    <div className="py-24 text-center">
      <h1 className="text-3xl font-semibold">Page not found</h1>
      <p className="mb-6 mt-2 text-muted">This address does not lead anywhere.</p>
      <Link href="/" className={buttonClass("primary")}>Go to Dashboard</Link>
    </div>
  );
}
