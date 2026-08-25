/**
 * /register is not a page. It is a URL people guess.
 *
 * Both ways into an account live on /signup, which carries the one form and the
 * choice between them. Keeping this route as a redirect means the guessable URL
 * and the link that used to live on the login screen both still land somewhere,
 * without a second form existing to drift out of step with the first.
 */
import { createFileRoute, redirect } from "@tanstack/react-router";

export const Route = createFileRoute("/register")({
  beforeLoad: () => {
    throw redirect({ to: "/signup" });
  },
});
