import { Suspense } from "react";
import Workbench from "@/components/Workbench";

export default function Page() {
  return (
    <Suspense fallback={<p className="loading">Loading FlipPoint</p>}>
      <Workbench />
    </Suspense>
  );
}
