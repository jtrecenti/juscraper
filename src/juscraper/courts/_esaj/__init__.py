"""Shared infrastructure for eSAJ-family cjsg and cjpg scrapers (refs #84, #487).

Internal package — prefix ``_`` signals that nothing here is public API.
Court clients consume :class:`~juscraper.courts._esaj.base.EsajSearchScraper` to avoid ~2800 lines of
near-duplicate POST+GET paginated download + HTML parse code across the
six eSAJ courts (TJAC/TJAL/TJAM/TJCE/TJMS/TJSP).
"""
