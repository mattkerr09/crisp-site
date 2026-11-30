"""Explicit engine fixture for offline sale tests. Production readers never import it.

The parallel Crisp job owns the engine update. This fixture exercises its agreed
constant names without changing, or falling back from, the real engine file.
"""
from contextlib import contextmanager
from unittest.mock import Mock, patch

import llms_txt
import sale_clock

ENGINE_SOURCE = '''PRICE_USD = 29
FOUNDING_OFF_USD = 19.01
LAUNCH_ENDS = "2026-12-03T07:59:59Z"
FREE_EXPORT_CAP_SECONDS = 15
'''


@contextmanager
def sale_engine():
    with patch.object(llms_txt, 'ENGINE', Mock(read_text=Mock(return_value=ENGINE_SOURCE))):
        yield


@contextmanager
def sale_site(site, today):
    """Run the existing generators against a text-only site and a fixed clock."""
    from contextlib import ExitStack
    import landing_pages
    import sitewide_chrome
    import thankyou_xsell

    with ExitStack() as stack:
        stack.enter_context(sale_engine())
        if today is not None:
            stack.enter_context(sale_clock.at(today))
        for module in (llms_txt, landing_pages, sitewide_chrome, thankyou_xsell):
            stack.enter_context(patch.object(module, "SITE", site))
        stack.enter_context(patch.object(sitewide_chrome, "FOUNDING_JS", site / "founding.js"))
        stack.enter_context(patch.object(thankyou_xsell, "FACTS", site / "_tools" / "december_prices.json"))
        yield
