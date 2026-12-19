#!/usr/bin/env python3
"""Retired diag counter fragments: zero-fill only (clean release).

The sound diag spare fragments that used to live in cave gaps
(dispatch / entry / qreject / retain counters) are removed.
Their functional paths are rerouted in the host modules:

  dispatch  toplcd tl_exp_dispatch now bl's the exp-snapshot
            fragment (diag_layout.EXP_SNAPSHOT_FRAG) directly;
            it still snapshots on event 6 and tail-calls
            sound_exp_event(event) for every event.
  entry     sound au_exp_event now bl's au_state_get (same
            contract: sound state or 0, magic/tail checked).
  qreject   sound au_trigger inlines the core busy++ (au_diag
            idx 2); the spare qreject counter is gone.
  retain    sound au_retain_play inlines the F_RETAINED set;
            the spare retain counter is gone.

Wake/reset counters (inline in sound_host) and the diag spare
words at block+8160..8199 are likewise no longer written; the
layout is preserved (sound state stays at block+8200) and the
spare words stay zero.  Core au_diag counters/API are kept.

assemble_fragments returns zero-filled fragments over exactly
the former code extents, so build_loader's static patches
write zeros over stock zeros and the address map / resident
coverage is unchanged.  Neighbouring fragments are untouched:
the dispatch extent ends where the slow trace fragment C
starts (0x10d3222a), qreject/retain keep their zero gaps
before RETAIN_FRAG / the sound host base.

Retired: cap_build 0x10d32366..0x10d32400 (now batch-wrap)
and cap_headers 0x1002f4c0..0x1002f500 stay zero-fill
(it is the slow stable alias backing -- never place code
there; see diag_layout.STABLE_ALIAS);
cap_publish 0x10d327ae..0x10d32850 now holds the exp_start
diag snapshot fragment.  The DSID descriptor is statically
patched to cave source/deps tables (slow_tier_host); no
runtime descriptor publish remains.
"""
import diag_layout as dl

DISPATCH_FRAG = dl.DISPATCH_FRAG
DISPATCH_END = 0x10D32240
ENTRY_FRAG = dl.ENTRY_FRAG
ENTRY_END = 0x10D32360
# Retired fragment ranges: zero-fill, unreferenced (build
# asserts); constants kept so the address map is preserved.
CAP_BUILD_FRAG = dl.CAP_BUILD_FRAG
CAP_BUILD_END = 0x10D32400
CAP_PUBLISH_FRAG = dl.CAP_PUBLISH_FRAG  # display padding
CAP_PUBLISH_END = 0x10D32850    # EXIF_RAT
QREJECT_FRAG = dl.QREJECT_FRAG       # apex gap
QREJECT_END = 0x10D497E0
RETAIN_FRAG = dl.RETAIN_FRAG
RETAIN_END = 0x10D497FA         # sound host base

# Former code extents (addr, end, name): zero-filled, never
# executed or referenced.  Ends are the former code ends, not
# the gap ends, so adjacent trace/sound code is not covered.
_ZERO_FRAGS = (
    # DISPATCH_FRAG / ENTRY_FRAG areas reused 2026-12-16 by
    # the DCIM fallback log-export fragments (build_loader
    # DCIM_LOGS / COPY_ONE_LOG); no longer zero-filled.
    # QREJECT/RETAIN + the apex tail reused 2026-12-18 by
    # menu_host.F_NEST_BACK (nested subpage back + HUD style
    # leaf, 0x10d49798..0x10d497fa); no longer zero-filled.
)
_GAP_ENDS = {
    DISPATCH_FRAG: DISPATCH_END,
    ENTRY_FRAG: ENTRY_END,
    QREJECT_FRAG: QREJECT_END,
    RETAIN_FRAG: RETAIN_END,
}


def assemble_fragments(ks=None):
    """[(addr, zero code, name)] over the former extents.

    ks is accepted (and ignored) so build_loader's existing
    call site keeps working; no code is assembled.
    """
    return [(addr, bytes(end - addr), name)
            for addr, end, name in _ZERO_FRAGS]


def check_fragments(frags):
    """Retired fragments are all zero, inside their gaps, and
    non-overlapping."""
    spans = []
    for addr, code, name in frags:
        assert not any(code), f"{name} not zero-fill"
        assert addr in _GAP_ENDS, f"{name} unexpected addr {addr:#x}"
        assert addr + len(code) <= _GAP_ENDS[addr], \
            f"{name} too big: {len(code)} > {_GAP_ENDS[addr] - addr}"
        spans.append((addr, addr + len(code), name))
    spans.sort()
    for (_, end, name), (addr2, _, name2) in zip(spans, spans[1:]):
        assert end <= addr2, f"{name} overlaps {name2}"
