"""
Sales Crediting Engine

Contains the complete Sales Crediting business logic.
"""


def run_sales_crediting(files, config):
    """
    Execute Sales Crediting logic.

    Parameters
    ----------
    files : dict
        Dictionary containing all uploaded DataFrames.

    config : dict
        Configuration selected by the user.

    Returns
    -------
    pandas.DataFrame
    """

    plpd = files["plpd"]

    ztt = files["ztt"]

    open_demo = files["open_demographics"]

    closed_demo = files["closed_demographics"]

    app_speciality = files["app_speciality"]

    exclusion = files["exclusion_list"]

    distribution = files["distribution"]

    # Business logic starts here

    return plpd