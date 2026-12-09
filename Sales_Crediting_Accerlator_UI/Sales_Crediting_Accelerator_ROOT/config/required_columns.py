REQUIRED_COLUMNS = {

    "plpd": {
        "display_name": "PLPD",
        "required_columns": [
            "NPI ID",
            "Product ID",
            "Product Name",
            "Prescription Date",
            "TRX",
            "NRx",
            "Distribution Channel",
        ],
    },

    "open_demographics": {
        "display_name": "Open Demographics",
        "required_columns": [
            "NPI ID",
            "ZIP",
            "Speciality Code",
        ],
    },

    "closed_demographics": {
        "display_name": "Closed Demographics",
        "required_columns": [
            "NPI ID",
            "ZIP",
            "Speciality Code",
        ],
    },

    "ztt": {
        "display_name": "ZTT",
        "required_columns": [
            "ZIP",
            "Territory Name",
        ],
    },

    "app_speciality": {
        "display_name": "app_speciality",
        "required_columns": [
            "Product ID",
            "Speciality Code",
            "Inclusion/Exclusion Flag",
        ],
    },

    "exclusion_list": {
        "display_name": "Exclusion List",
        "required_columns": [
            "Product ID",
            "NPI ID",
            "Inclusion/Exclusion Flag",
        ],
    },

    "icd_approved": {
        "display_name": "ICD Approved",
        "required_columns": [
            "Approved ICD Codes",
        ],
    },

    "distribution": {
        "display_name": "Distribution",
        "required_columns": [
            "Inclusion/Exclusion Flag",
            "Product ID",
            "Distribution Channel",
        ],
    },
}
