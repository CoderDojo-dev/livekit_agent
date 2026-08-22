import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ChevronDown, LogOut, Settings, ShieldCheck } from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import { Avatar } from "@/components/nexus/primitives";
import { useTranslation } from "@/lib/nexus/i18n";
import { usePrefersReducedMotion } from "@/lib/nexus/motion-tokens";
import { hasRank, type BackendRole } from "@/lib/api/session";
import { cn } from "@/lib/utils";

/**
 * components/nexus/account-menu.tsx — the identity control, top-trailing corner.
 *
 * Ported from the customer portal's <AccountMenu>, because the two products should not disagree
 * about where your own account lives. What the console had instead was three separate things
 * strewn along the bar: a name/role text block, an avatar next to it, and — after a hairline — a
 * bare sign-out IconButton. That put the single most destructive control on the screen one
 * unlabelled click away, sitting directly beside the theme toggle, with nothing between them but
 * a 1px rule. The two were fired by mistake for exactly the reason you would expect.
 *
 * Everything about YOU is now behind one control that has to be opened first, and sign-out is the
 * last item in it, below a divider.
 *
 * THREE ITEMS, matching the portal's three:
 *  - Settings, which is where the console's password change, session revocation and appearance
 *    controls already live;
 *  - Audit, the accountability trail — administrators only, gated on the same `minimumRole` the
 *    sidebar entry uses, so the menu can never offer a destination the route would refuse;
 *  - Sign out.
 *
 * "Sign out of every device" is deliberately NOT here even though the endpoint exists and would
 * have made a fourth item. It signs out every operator session including the current one; it
 * belongs behind the confirmation it already has on /settings, not one click from a menu opened
 * by accident.
 */
export function AccountMenu({
  name,
  email,
  role,
  initials,
  backendRole,
  onSignOut,
}: {
  name: string;
  email: string;
  role: string;
  initials: string;
  backendRole: BackendRole | undefined;
  onSignOut: () => void;
}) {
  const { t } = useTranslation();
  const reduced = usePrefersReducedMotion();
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  // The sidebar hides /audit below administrateur; offering it here would be a menu item that
  // routes to a refusal.
  const canSeeAudit = backendRole !== undefined && hasRank({ role: backendRole }, "administrateur");

  return (
    <div ref={wrapper} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("shell.account")}
        onClick={() => setOpen((value) => !value)}
        className="flex h-9 items-center gap-sp-4 rounded-r-3 px-sp-3 text-ink-3 transition-colors duration-[120ms] hover:bg-surface-2 hover:text-ink-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Avatar initials={initials} size="sm" />
        <span className="t-ui hidden max-w-[160px] truncate md:block">{name}</span>
        <ChevronDown
          className={cn("size-3.5 transition-transform duration-[120ms]", open && "rotate-180")}
          aria-hidden="true"
        />
      </button>

      <AnimatePresence>
        {open ? (
          /* end-0, not right-0: under dir="rtl" the menu hangs from the other edge. */
          <motion.div
            role="menu"
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.985 }}
            transition={{ duration: reduced ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
            className="absolute end-0 top-11 z-40 w-64 overflow-hidden rounded-r-3 border border-stroke-default bg-surface-4 shadow-elev-3"
          >
            <div className="border-b border-stroke-subtle px-sp-6 py-sp-5">
              <div className="t-body-strong truncate text-ink-1">{name}</div>
              <div className="t-caption truncate text-ink-4">{email}</div>
              <div className="t-micro mt-sp-2 text-ink-5">{role}</div>
            </div>

            <div className="p-sp-2">
              <MenuLink
                to="/settings"
                icon={Settings}
                label={t("nav.settings")}
                onDone={() => setOpen(false)}
              />
              {canSeeAudit ? (
                <MenuLink
                  to="/audit"
                  icon={ShieldCheck}
                  label={t("nav.audit")}
                  onDone={() => setOpen(false)}
                />
              ) : null}
            </div>

            <div className="border-t border-stroke-subtle p-sp-2">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  onSignOut();
                }}
                className="t-ui flex h-9 w-full items-center gap-sp-5 rounded-r-2 px-sp-4 text-start text-ink-3 transition-colors duration-[120ms] hover:bg-surface-5 hover:text-ink-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <LogOut className="size-3.5" aria-hidden="true" />
                {t("shell.signOut")}
              </button>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function MenuLink({
  to,
  icon: Icon,
  label,
  onDone,
}: {
  to: string;
  icon: typeof Settings;
  label: string;
  onDone: () => void;
}) {
  return (
    <Link
      to={to}
      role="menuitem"
      onClick={onDone}
      className="t-ui flex h-9 items-center gap-sp-5 rounded-r-2 px-sp-4 text-ink-3 transition-colors duration-[120ms] hover:bg-surface-5 hover:text-ink-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {label}
    </Link>
  );
}
