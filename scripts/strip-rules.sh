#!/bin/bash
# strip-rules.sh — the strip pipeline for sync-from-upstream.sh.
#
# This file is sourced by sync-from-upstream.sh. It must define one function:
# `strip_stdin`, which reads stdin, applies transformations, and writes to stdout.
#
# EDIT THIS FILE when you fork programizer from an upstream that uses brand names
# you don't want carried over. The default strip pipeline below is a no-op — it
# passes content through unchanged. Add sed passes to strip specific tokens.

strip_stdin() {
  # No-op by default: pass content through unchanged.
  cat

  # Example customization — strip upstream brand names:
  # sed -e 's/UpstreamProduct/YourProduct/g' \
  #     -e 's/upstream-product/your-product/g' \
  #     -e '/UPSTREAM_SPECIFIC_SECTION_START/,/UPSTREAM_SPECIFIC_SECTION_END/d'

  # Example — strip specific decision references:
  # sed -E 's/DEC-01[0-9]//g' \
  #     -e 's/ADR #[0-9]+//g'

  # Example — strip sentences referencing a specific domain vocabulary:
  # sed -e '/SOME_DOMAIN_TERM/d' \
  #     -e '/ANOTHER_TERM/d'
}
