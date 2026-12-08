REQUIRED_FILES = [
    {
        "id": "plpd",
        "display_name": "PLPD",
        "target_table": "stg_plpd_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "PLPD source data"
    },
    {
        "id": "ztt",
        "display_name": "ZTT",
        "target_table": "stg_ztt_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "ZTT source data"
    },
    {
        "id": "open_demographics",
        "display_name": "Open Demographics",
        "target_table": "stg_open_demographics_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Open territory demographics"
    },
    {
        "id": "closed_demographics",
        "display_name": "Closed Demographics",
        "target_table": "stg_closed_demographics_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Closed territory demographics"
    },
    {
        "id": "exclusion_list",
        "display_name": "Exclusion List",
        "target_table": "stg_exclusion_list_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Exclusion records",
        "enabled_by": "customer_list"
    },
    {
        "id": "app_speciality",
        "display_name": "App Speciality",
        "target_table": "dim_app_spec_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Application speciality mapping",
        "enabled_by": "speciality_check"
    },
    {
        "id": "distribution",
        "display_name": "Distribution",
        "target_table": "stg_distribution_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Distribution hierarchy",
        "enabled_by": "distribution"
    },
    {
        "id": "icd_approved",
        "display_name": "ICD Approved",
        "target_table": "dim_icd_approved_v2",
        "extensions": ["csv", "xlsx"],
        "required": True,
        "description": "Approved ICD codes",
        "enabled_by": "icd_check"
    }
]
