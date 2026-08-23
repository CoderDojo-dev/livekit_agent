import { createFileRoute } from "@tanstack/react-router";
import { DisputesPage } from "@/components/disputes/disputes-page";
import { pageTitle } from "@/lib/nexus/brand";

export const Route = createFileRoute("/disputes")({
  head: () => ({
    meta: [
      { title: pageTitle("Claims") },
      {
        name: "description",
        content:
          "Billing claims raised by customers: the contested amount, the reason, the deadline, and the decision.",
      },
      { property: "og:title", content: pageTitle("Claims") },
      { property: "og:description", content: "Every billing claim and how it was answered." },
    ],
  }),
  component: DisputesPage,
});
