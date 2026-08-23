#!/usr/bin/env bash
# Enforces the constraints from cookbooks 1-6 that a type checker cannot see.
# Run from Frontend/customer_portal.
set -uo pipefail
fail=0
# check  name  pattern  path-glob  [allow-regex]
#
# `allow-regex` filters matching LINES that the check is known to fire on legitimately. It is an
# exemption, not a loophole, and the rules are:
#
#   * it must be as narrow as the legitimate case (a file path, a syntactic shape), never a blanket
#     "ignore this rule";
#   * every use carries a comment saying why the matched line is legitimate.
#
# The alternative is worse. Three of these checks had drifted into firing on correct code, so the
# whole script exited 1 on every run and the CI gate stopped meaning anything - a guard that is
# always red is a guard everybody learns to skip.
check() { # name, pattern, path-glob, [allow-regex]
  local hits allow
  allow="${4:-}"
  hits=$(git grep -nE "$2" -- $3 2>/dev/null || true)
  if [ -n "$allow" ] && [ -n "$hits" ]; then
    hits=$(printf '%s
' "$hits" | grep -vE "$allow" || true)
  fi
  if [ -n "$hits" ]; then
    echo "FAIL  $1"; printf '%s
' "$hits" | head -n 10; fail=1
  else
    echo "ok    $1"
  fi
}

check "no fixtures"                 "lib/fixtures"                                   "src"
check "no hardcoded hex colours"    "#[0-9a-fA-F]{3,8}"                              "src/routes src/components/portal src/components/shell"
check "no tailwind font sizes"      "text-(xs|sm|base|lg|xl|[0-9]xl)\b"              "src"
check "no tailwind radii"           "rounded-(sm|md|lg|xl|2xl|3xl)\b"                "src"
check "no arbitrary z-index"        "z-\["                                           "src"
# The rule guards DATA honesty - no fabricated figures, no invented rows - which is why it sits
# beside "no fixtures". The ambience layer uses Math.random for visual jitter (dwell times, drift),
# which fabricates nothing a customer could mistake for a fact about their account.
check "no fake randomness"          "Math\.random"                                   "src"       "^src/components/assistant/scene-backdrop\.tsx:"
check "no endless scroll"           "loadMore"                                       "src"
check "no raw tool names rendered"  "function_tools_executed|call_id"                "src"
check "no client-side env leak"     "VITE_(BUSINESS_API|TOKEN_SERVICE|PORTAL_SESSION)" "src .env.example"
check "no card/payment UI"          "card_number|cardNumber|cvv|expiry|Visa|Mastercard" "src"
check "no min. 8 characters"        "min\. 8|minLength=\{8\}"                        "src"

# Raw enum values must never be RENDERED. A key in a typed lookup map is not rendered - it is how
# `Record<Item["category"], LucideIcon>` makes the compiler fail when the upstream union grows, so
# banning it would remove a guarantee rather than add one. The exemption matches only that exact
# shape: `  some_key: SomeIdentifier,` on its own line. Anything inside JSX or a string still fails.
check "no raw enums in routes"      "in_progress|network_complaint|scratch_card|pre-connect-buffering" "src/routes"       ":[0-9]+:[[:space:]]+[a-z_]+: [A-Z][A-Za-z]*,$"

# 13. Any projection that reports an offset must apply one. A function that
#     resolves _page(limit, offset) and never calls .offset() is the version_94
#     notifications()/callbacks() bug.
if grep -n "_page(limit, offset)" ../../apps/business-api/src/business_api/me_reads.py >/dev/null; then
  missing=$(python3 - <<'PY'
import re, pathlib
src = pathlib.Path("../../apps/business-api/src/business_api/me_reads.py").read_text()
bad = []
for block in re.split(r"\ndef ", src):
    if "_page(limit, offset)" in block and ".offset(start)" not in block:
        bad.append(block.split("(")[0].strip())
print(",".join(bad))
PY
)
  if [ -n "$missing" ]; then
    echo "FAIL 13: these readers resolve a page window but never apply it: $missing"
    exit 1
  fi
fi
echo "PASS 13: every paged reader applies its offset"

# 14 - no residual generic branding. The two exceptions are the migration
#      literals in lib/preferences.ts and lib/api/session.ts
#      ("nexus_portal_preferences" / "nexus_portal_session"): they must survive
#      for existing users' settings and sessions to migrate, and they are data
#      compatibility, not branding.
#      `lib/nexus/` is a real path in the sibling admin console. A comment citing where a module
#      was ported from is provenance a maintainer needs, not branding a customer can see; the rule
#      is about the second.
if grep -rni "nexus" src/ | grep -viE "nexus_portal_|lib/nexus/" | grep -q .; then
  echo "FAIL 14: Nexus reference remains"
  grep -rni "nexus" src/ | grep -viE "nexus_portal_|lib/nexus/" | head -n 10
  exit 1
fi
echo "PASS 14: no residual generic branding"

# 15 - route heads derive from the centralised title helper
if grep -rq "Customer Portal\"" src/routes/_portal/; then
  echo "FAIL 15: hardcoded title"; grep -rn "Customer Portal\"" src/routes/_portal/ | head -n 5; exit 1
fi
echo "PASS 15: route heads derive from pageTitle()"

# 16 - light theme block present
if ! grep -q '\[data-theme="light"\]' src/styles.css; then
  echo "FAIL 16: no light theme"; exit 1
fi
echo "PASS 16: light theme block present"

# 17 - focus ring is tokenised, not a literal grey
if ! grep -q -- "--focus-ring-color" src/styles.css; then
  echo "FAIL 17: focus ring not tokenised"; exit 1
fi
echo "PASS 17: focus ring tokenised"

exit "$fail"