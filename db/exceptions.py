class BusinessException(Exception):  
    """Expected, data-driven failure — e.g. invoice already posted."""

class ApplicationException(Exception):
    """Unexpected, system-driven failure — e.g. database connection error."""

class NoInventory(Exception):
    """File-related failure — e.g. input file not found."""