"""The jurisdictions the library ships with."""
from decimal import Decimal
from invoicing.tax.rates import TaxRates
from invoicing.tax.table import TaxTable

# Example rates for the jurisdictions the library ships with. They are sample
# figures for this library, not tax advice. The standard rate is for most goods
# and the reduced rate for food, books and similar goods.
EUROPEAN_RATES = {
    "AT": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.10")),  # Austria
    "BE": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.06")),  # Belgium
    "BG": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.09")),  # Bulgaria
    "CY": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.09")),  # Cyprus
    "CZ": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.12")),  # Czechia
    "DE": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.07")),  # Germany
    "DK": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.25")),  # Denmark
    "EE": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.09")),  # Estonia
    "ES": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.10")),  # Spain
    "FI": TaxRates(standard=Decimal("0.255"), reduced=Decimal("0.14")),  # Finland
    "FR": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.055")),  # France
    "GR": TaxRates(standard=Decimal("0.24"), reduced=Decimal("0.13")),  # Greece
    "HR": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.13")),  # Croatia
    "HU": TaxRates(standard=Decimal("0.27"), reduced=Decimal("0.18")),  # Hungary
    "IE": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.135")),  # Ireland
    "IT": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.10")),  # Italy
    "LT": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),  # Lithuania
    "LU": TaxRates(standard=Decimal("0.17"), reduced=Decimal("0.08")),  # Luxembourg
    "LV": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.12")),  # Latvia
    "MT": TaxRates(standard=Decimal("0.18"), reduced=Decimal("0.05")),  # Malta
    "NL": TaxRates(standard=Decimal("0.21"), reduced=Decimal("0.09")),  # Netherlands
    "PL": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.08")),  # Poland
    "PT": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.06")),  # Portugal
    "RO": TaxRates(standard=Decimal("0.19"), reduced=Decimal("0.09")),  # Romania
    "SE": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.12")),  # Sweden
    "SI": TaxRates(standard=Decimal("0.22"), reduced=Decimal("0.095")),  # Slovenia
    "SK": TaxRates(standard=Decimal("0.23"), reduced=Decimal("0.10")),  # Slovakia
}

# Other European countries.
OTHER_RATES = {
    "CH": TaxRates(standard=Decimal("0.081"), reduced=Decimal("0.026")),  # Switzerland
    "GB": TaxRates(standard=Decimal("0.20"), reduced=Decimal("0.05")),  # United Kingdom
    "IS": TaxRates(standard=Decimal("0.24"), reduced=Decimal("0.11")),  # Iceland
    "NO": TaxRates(standard=Decimal("0.25"), reduced=Decimal("0.15")),  # Norway
}

# United States: sales tax by state. Food and books are mostly not taxed, so the reduced rate is zero.
US_STATE_RATES = {
    "US-AK": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Alaska
    "US-AL": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Alabama
    "US-AR": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Arkansas
    "US-AZ": TaxRates(standard=Decimal("0.056"), reduced=Decimal("0")),  # Arizona
    "US-CA": TaxRates(standard=Decimal("0.0725"), reduced=Decimal("0")),  # California
    "US-CO": TaxRates(standard=Decimal("0.029"), reduced=Decimal("0")),  # Colorado
    "US-CT": TaxRates(standard=Decimal("0.0635"), reduced=Decimal("0")),  # Connecticut
    "US-DE": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Delaware
    "US-FL": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Florida
    "US-GA": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Georgia
    "US-HI": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Hawaii
    "US-IA": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Iowa
    "US-ID": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Idaho
    "US-IL": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Illinois
    "US-IN": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Indiana
    "US-KS": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Kansas
    "US-KY": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Kentucky
    "US-LA": TaxRates(standard=Decimal("0.0445"), reduced=Decimal("0")),  # Louisiana
    "US-MA": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Massachusetts
    "US-MD": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Maryland
    "US-ME": TaxRates(standard=Decimal("0.055"), reduced=Decimal("0")),  # Maine
    "US-MI": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Michigan
    "US-MN": TaxRates(standard=Decimal("0.06875"), reduced=Decimal("0")),  # Minnesota
    "US-MO": TaxRates(standard=Decimal("0.04225"), reduced=Decimal("0")),  # Missouri
    "US-MS": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Mississippi
    "US-MT": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Montana
    "US-NC": TaxRates(standard=Decimal("0.0475"), reduced=Decimal("0")),  # North Carolina
    "US-ND": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # North Dakota
    "US-NE": TaxRates(standard=Decimal("0.055"), reduced=Decimal("0")),  # Nebraska
    "US-NH": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # New Hampshire
    "US-NJ": TaxRates(standard=Decimal("0.06625"), reduced=Decimal("0")),  # New Jersey
    "US-NM": TaxRates(standard=Decimal("0.04875"), reduced=Decimal("0")),  # New Mexico
    "US-NV": TaxRates(standard=Decimal("0.0685"), reduced=Decimal("0")),  # Nevada
    "US-NY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # New York
    "US-OH": TaxRates(standard=Decimal("0.0575"), reduced=Decimal("0")),  # Ohio
    "US-OK": TaxRates(standard=Decimal("0.045"), reduced=Decimal("0")),  # Oklahoma
    "US-OR": TaxRates(standard=Decimal("0"), reduced=Decimal("0")),  # Oregon
    "US-PA": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Pennsylvania
    "US-RI": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Rhode Island
    "US-SC": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # South Carolina
    "US-SD": TaxRates(standard=Decimal("0.042"), reduced=Decimal("0")),  # South Dakota
    "US-TN": TaxRates(standard=Decimal("0.07"), reduced=Decimal("0")),  # Tennessee
    "US-TX": TaxRates(standard=Decimal("0.0625"), reduced=Decimal("0")),  # Texas
    "US-UT": TaxRates(standard=Decimal("0.0485"), reduced=Decimal("0")),  # Utah
    "US-VA": TaxRates(standard=Decimal("0.043"), reduced=Decimal("0")),  # Virginia
    "US-VT": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # Vermont
    "US-WA": TaxRates(standard=Decimal("0.065"), reduced=Decimal("0")),  # Washington
    "US-WI": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # Wisconsin
    "US-WV": TaxRates(standard=Decimal("0.06"), reduced=Decimal("0")),  # West Virginia
    "US-WY": TaxRates(standard=Decimal("0.04"), reduced=Decimal("0")),  # Wyoming
}

# Canada: the federal tax and the provincial tax together. Books are zero-rated.
CANADIAN_RATES = {
    "CA-AB": TaxRates(standard=Decimal("0.05"), reduced=Decimal("0")),  # Alberta
    "CA-BC": TaxRates(standard=Decimal("0.12"), reduced=Decimal("0.05")),  # British Columbia
    "CA-MB": TaxRates(standard=Decimal("0.12"), reduced=Decimal("0.05")),  # Manitoba
    "CA-NB": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # New Brunswick
    "CA-NL": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Newfoundland and Labrador
    "CA-NS": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Nova Scotia
    "CA-ON": TaxRates(standard=Decimal("0.13"), reduced=Decimal("0")),  # Ontario
    "CA-PE": TaxRates(standard=Decimal("0.15"), reduced=Decimal("0")),  # Prince Edward Island
    "CA-QC": TaxRates(standard=Decimal("0.14975"), reduced=Decimal("0")),  # Quebec
    "CA-SK": TaxRates(standard=Decimal("0.11"), reduced=Decimal("0.05")),  # Saskatchewan
}

# Australia: one goods and services tax for the whole country. Basic food is not taxed.
AUSTRALIAN_RATES = {"AU": TaxRates(standard=Decimal("0.10"), reduced=Decimal("0"))}

SAMPLE_RATES = {**EUROPEAN_RATES, **OTHER_RATES, **US_STATE_RATES, **CANADIAN_RATES, **AUSTRALIAN_RATES}

# Names of the jurisdictions, for documents and reports.
JURISDICTION_NAMES = {
    "AT": "Austria",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CH": "Switzerland",
    "CY": "Cyprus",
    "CZ": "Czechia",
    "DE": "Germany",
    "DK": "Denmark",
    "EE": "Estonia",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GB": "United Kingdom",
    "GR": "Greece",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IS": "Iceland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "MT": "Malta",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "US-AK": "Alaska, United States",
    "US-AL": "Alabama, United States",
    "US-AR": "Arkansas, United States",
    "US-AZ": "Arizona, United States",
    "US-CA": "California, United States",
    "US-CO": "Colorado, United States",
    "US-CT": "Connecticut, United States",
    "US-DE": "Delaware, United States",
    "US-FL": "Florida, United States",
    "US-GA": "Georgia, United States",
    "US-HI": "Hawaii, United States",
    "US-IA": "Iowa, United States",
    "US-ID": "Idaho, United States",
    "US-IL": "Illinois, United States",
    "US-IN": "Indiana, United States",
    "US-KS": "Kansas, United States",
    "US-KY": "Kentucky, United States",
    "US-LA": "Louisiana, United States",
    "US-MA": "Massachusetts, United States",
    "US-MD": "Maryland, United States",
    "US-ME": "Maine, United States",
    "US-MI": "Michigan, United States",
    "US-MN": "Minnesota, United States",
    "US-MO": "Missouri, United States",
    "US-MS": "Mississippi, United States",
    "US-MT": "Montana, United States",
    "US-NC": "North Carolina, United States",
    "US-ND": "North Dakota, United States",
    "US-NE": "Nebraska, United States",
    "US-NH": "New Hampshire, United States",
    "US-NJ": "New Jersey, United States",
    "US-NM": "New Mexico, United States",
    "US-NV": "Nevada, United States",
    "US-NY": "New York, United States",
    "US-OH": "Ohio, United States",
    "US-OK": "Oklahoma, United States",
    "US-OR": "Oregon, United States",
    "US-PA": "Pennsylvania, United States",
    "US-RI": "Rhode Island, United States",
    "US-SC": "South Carolina, United States",
    "US-SD": "South Dakota, United States",
    "US-TN": "Tennessee, United States",
    "US-TX": "Texas, United States",
    "US-UT": "Utah, United States",
    "US-VA": "Virginia, United States",
    "US-VT": "Vermont, United States",
    "US-WA": "Washington, United States",
    "US-WI": "Wisconsin, United States",
    "US-WV": "West Virginia, United States",
    "US-WY": "Wyoming, United States",
    "CA-AB": "Alberta, Canada",
    "CA-BC": "British Columbia, Canada",
    "CA-MB": "Manitoba, Canada",
    "CA-NB": "New Brunswick, Canada",
    "CA-NL": "Newfoundland and Labrador, Canada",
    "CA-NS": "Nova Scotia, Canada",
    "CA-ON": "Ontario, Canada",
    "CA-PE": "Prince Edward Island, Canada",
    "CA-QC": "Quebec, Canada",
    "CA-SK": "Saskatchewan, Canada",
    "AU": "Australia",
}

# The default seller lives in Germany, so sales to businesses in other EU countries are reverse charged.
DEFAULT_TAX_TABLE = TaxTable(SAMPLE_RATES, home_country="DE")


def jurisdiction_name(key: str) -> str:
    """Return the name of a jurisdiction key such as "US-CA". An unknown key comes back as it is, in upper case."""
    cleaned = key.strip().upper()
    return JURISDICTION_NAMES.get(cleaned, cleaned)
