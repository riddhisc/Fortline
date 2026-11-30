# Mapping-profile import regression

The original failure was in the saved-profile path: a customer profile could pin only one or two columns, but the import treated the profile as a complete map. Required canonical fields that were still present under safe aliases in the uploaded CSV were reported as missing, so the implementation endpoint returned HTTP 400 instead of importing the file.

Fortline now merges the saved profile over the safe auto-suggestion map. Explicit profile choices win, while omitted fields can still resolve from known aliases. The regression test `test_saved_mapping_profile_fills_omitted_required_aliases` covers the partial-profile case, and the existing API/FDE profile-run tests passed with it: `3 passed, 2 warnings in 4.59s` in the Linux test container.
