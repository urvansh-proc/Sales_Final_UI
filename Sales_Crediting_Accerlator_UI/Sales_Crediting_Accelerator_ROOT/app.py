    section("IC quarter", "Choose the IC quarter to include in this crediting run.")
    c_quarter, c_year, c_start, c_end = st.columns(4)
    if periods:
        year = c_year.selectbox("IC Year", sorted(periods), key="cfg_year_sel", on_change=_dirty)
        quarter = c_quarter.selectbox("IC Quarter", periods[year], key="cfg_quarter_sel", on_change=_dirty)
        plpd = profile.get("plpd") or {}
        st.caption(f"Available IC quarters are based on the PLPD dates ({plpd.get('date_min')} to {plpd.get('date_max')}).")
    else:
        year = c_year.text_input("Year", key="cfg_year_txt", placeholder="e.g. 2026", on_change=_dirty).strip()
        quarter = c_quarter.selectbox("IC Quarter", QUARTERS, key="cfg_quarter_txt", on_change=_dirty)
        st.caption("Upload the PLPD file and map its Prescription Date to see the available IC quarters.")
    start_text, end_text = _quarter_dates(year, quarter)
    c_start.text_input("Start Date", value=start_text, disabled=True)
    c_end.text_input("End Date", value=end_text, disabled=True)
    html('<hr class="sc-divider">')

    # ---- input files + their mapping
    section("Core source files", "Upload the prescription, territory and HCP demographic files used for this run.")
    _upload_grid(CORE_FILES)
    _mapping_block([f[0] for f in CORE_FILES])
    _persist_mapping()

    # The period list is read from the PLPD file using its mapped columns. When the file or its mapping
    # just changed, read it again and redraw so the period selectors above show the new values.
    profile_after = get_profile(files, mapping_state)
    if (period_options(profile_after), profile_problems(profile_after)) != (periods, profile_problems(profile)):
        st.rerun()
    html('<hr class="sc-divider">')

    # ---- time period for the demographic selection
    section("Demographic selection",
            "Choose which demographic records are used when checking HCP specialty.")
    spec_rule = st.selectbox("Time period", LEGACY_RULES, key="cfg_spec_rule", on_change=_dirty,
                             format_func=lambda v: RULE_LABELS.get(v, v))
    st.caption("AND requires approval in both files; OR requires approval in either file. Frozen alignment uses open demographics, while Latest alignment uses closed demographics.")
    html('<hr class="sc-divider">')

    # ---- crediting conflicts from in-quarter territory changes (+ split)
    section("Territory changes", "Choose how sales are handled when a territory changes during the IC quarter.")
    terr_rule = st.selectbox("Territory crediting approach", LEGACY_RULES,
                             key="cfg_terr_rule", on_change=_dirty,
                             format_func=lambda v: TERRITORY_RULE_LABELS.get(v, v))
    split_credit = terr_rule == SPLIT_CREDIT_RULE     # only splitting credit needs an open/closed proportion
    if split_credit:
        st.markdown("**Split proportion**")
        st.caption("Set the share of eligible sales assigned to open and closed territories. The two percentages must add up to 100%.")
        c1, c2, c3 = st.columns(3)
        c1.text_input("Split Type", value="Custom", disabled=True)
        open_split = c2.number_input("Open credit (%)", 0, 100, step=1, key="cfg_open", on_change=_dirty)
        closed_split = c3.number_input("Closed credit (%)", 0, 100, step=1, key="cfg_closed", on_change=_dirty)
        total = int(open_split) + int(closed_split)
        (st.success if total == 100 else st.error)(
            f"Total allocation: {total}%" + ("" if total == 100 else " - must equal 100%"))
    else:
        open_split, closed_split = int(saved["open_split"]), int(saved["closed_split"])   # not used for this rule
        total = int(open_split) + int(closed_split)
    split_ok = (not split_credit) or total == 100
    html('<hr class="sc-divider">')

    # ---- rule files + their mapping
    section("Eligibility files", "Upload the supporting files for the checks selected in the eligibility levels below.")
    _upload_grid(RULE_FILES)
    _mapping_block([f[0] for f in RULE_FILES])
    _persist_mapping()
    html('<hr class="sc-divider">')

    # ---- levels
    section("Eligibility rules",
            "Group checks into levels. A sale must pass at least one check in each level; a check can appear in only one level.")
    for col, n in zip(st.columns(3, gap="medium"), FILTER_LEVELS):
        elsewhere = {r for m in FILTER_LEVELS if m != n for r in st.session_state[f"cfg_lvl_{m}"]}
        col.multiselect(
            f"Level {n}", [f["id"] for f in FILTERS if f["id"] not in elsewhere], key=f"cfg_lvl_{n}",
            format_func=FILTER_LABELS.get, placeholder="Select rules", on_change=_dirty,
        )
    levels_final = clean_levels({str(n): st.session_state[f"cfg_lvl_{n}"] for n in FILTER_LEVELS})
    st.info("Eligibility rule: " + logic_text({"levels": levels_final}))

    current = {
        "year": str(year).strip(), "quarter": quarter,
        "products": [], "territories": [], "filter_logic": "AND",   # no sales scope: everything is included
        "territory_rule": terr_rule, "speciality_rule": spec_rule,
        "levels": levels_final,
        "open_split": int(open_split), "closed_split": int(closed_split),
    }
    current = with_derived(current)
    period_ok = period_is_valid(current, profile_after)
    if current["year"] and not period_ok:
        st.error("This period is not valid" + (" for the uploaded data." if periods else ": use a 4-digit year."))

    # ---- autosave: a change you make is saved straight away
    if st.session_state.get("_cfg_dirty") and split_ok and (period_ok or not current["year"]):
        try:
            save_config(current)
            st.session_state["_cfg_dirty"] = False
            st.caption("Saved")
        except Exception as exc:
            st.warning(f"Could not save the rules to the Volume: {exc}")

    html('<hr class="sc-divider">')

    # ---- run
    section("Review and run")
    NEEDED_NOW = needed_file_ids(current)
    uploaded_ids = [fid for fid in NEEDED_NOW if files.get(fid, {}).get("path")]
    missing_ids = [fid for fid in NEEDED_NOW if fid not in uploaded_ids]
    st.progress(len(uploaded_ids) / len(NEEDED_NOW), text=f"{len(uploaded_ids)} of {len(NEEDED_NOW)} required files uploaded")
    mapped_ok = all(
        all(mapping_state.get(fid, {}).get(c) for c in required_columns_for(fid, current))
        for fid in NEEDED_NOW
    )
    ready = not missing_ids and mapped_ok and period_ok and split_ok and runner.job_configured()

    if not runner.job_configured():
        st.error("The Databricks job is not connected. Add the job as an App resource with the key `job`, then redeploy the app.")
    elif missing_ids:
        st.info("Upload the remaining files to continue: " + ", ".join(NAMES[i] for i in missing_ids) + ".")
    elif not mapped_ok:
        st.info("Finish mapping the required columns before running the calculation.")
    elif not period_ok:
        st.warning("Choose an IC quarter covered by the uploaded PLPD data.")
    elif not split_ok:
        st.warning("The open and closed credit percentages must add up to 100%.")
    else:
        st.success(f"Ready to run for {current['quarter']} {current['year']}.")

    b1, _, b2 = st.columns([1, 2, 1])
    b1.button("Reset rules", on_click=_reset_rules, use_container_width=True)
    if b2.button("Run crediting", type="primary", disabled=not ready, use_container_width=True):
        try:
            save_config(current)
            st.session_state.pop("view_run_id", None)
            st.session_state.pop("_run_failure", None)
            clear_output()          # never show an earlier run's results next to a new run
            runner.start_run()
        except Exception as exc:
            st.error(f"The crediting run could not be started: {exc}")
        else:
            st.rerun()

footer()
