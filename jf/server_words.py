"""F3, the sentences the setup routes send in the language of the profile (the answer's `message`, `button` and `note`).
The routes build their sentences from English packs (packs/wizard_copy.json, the MailError texts of jf/mail/*.py); an answer whose text is one of those sentences is said from the catalogue
(rows srv.*, en-GB = the English text, so English never changes) when the profile's ui_language is another. Texts with {name} placeholders match as patterns. A sentence not in the catalogue is left as it is.
Rows are read through literal i18n.t() calls so the wording standard sees each one used. Generated once from the packs; tests/test_server_words_swedish.py keeps the table and the packs in step."""
import re

from . import i18n
from jf.core import errlog

FIELDS = ("message", "button", "note", "text", "error", "reason", "why", "help", "example", "instructions", "found", "warning", "what")
LISTS = ("steps",)      # S14-12: the dashboard routes use error, reason, why ... too
_SAY = {
    "srv.not_opened_title": lambda lang: i18n.t("srv.not_opened_title", lang),       # the page a browser without the start address gets (launch_key)
    "srv.not_opened_text": lambda lang: i18n.t("srv.not_opened_text", lang),
    "srv.not_opened_why": lambda lang: i18n.t("srv.not_opened_why", lang),
    "srv.rec_word_bad": lambda lang: i18n.t("srv.rec_word_bad", lang),
    "srv.rec_choice_bad": lambda lang: i18n.t("srv.rec_choice_bad", lang),
    "srv.rec_key_bad": lambda lang: i18n.t("srv.rec_key_bad", lang),
    "srv.rec_list_full": lambda lang: i18n.t("srv.rec_list_full", lang),
    "srv.rec_words_full": lambda lang: i18n.t("srv.rec_words_full", lang),
    "srv.rec_text_bad": lambda lang: i18n.t("srv.rec_text_bad", lang),
    "srv.rec_firm_empty": lambda lang: i18n.t("srv.rec_firm_empty", lang),
    "srv.rec_email_bad": lambda lang: i18n.t("srv.rec_email_bad", lang),
    "srv.rec_date_bad": lambda lang: i18n.t("srv.rec_date_bad", lang),
    "srv.rec_date_past": lambda lang: i18n.t("srv.rec_date_past", lang),
    "srv.rec_gone": lambda lang: i18n.t("srv.rec_gone", lang),
    "srv.rec_undo_bad": lambda lang: i18n.t("srv.rec_undo_bad", lang),
    "srv.rec_picks_unreadable": lambda lang: i18n.t("srv.rec_picks_unreadable", lang),
    "srv.report_date_bad": lambda lang: i18n.t("srv.report_date_bad", lang),
    "srv.report_date_check": lambda lang: i18n.t("srv.report_date_check", lang),
    "srv.report_date_conflict": lambda lang: i18n.t("srv.report_date_conflict", lang),
    "srv.mail_confirm_bad": lambda lang: i18n.t("srv.mail_confirm_bad", lang),
    "srv.mail_confirm_pending": lambda lang: i18n.t("srv.mail_confirm_pending", lang),
    "srv.mail_follow_write": lambda lang: i18n.t("srv.mail_follow_write", lang),
    "srv.mail_undo_bad": lambda lang: i18n.t("srv.mail_undo_bad", lang),
    "srv.mail_undo_conflict": lambda lang: i18n.t("srv.mail_undo_conflict", lang),
    "srv.marks_invalid_changes": lambda lang: i18n.t("srv.marks_invalid_changes", lang),
    "srv.that_file_is_not_a": lambda lang: i18n.t("srv.that_file_is_not_a", lang),
    "srv.choose_another_file": lambda lang: i18n.t("srv.choose_another_file", lang),
    "srv.no_file_was_chosen": lambda lang: i18n.t("srv.no_file_was_chosen", lang),
    "srv.s14_cv_not_in_folder": lambda lang: i18n.t("srv.s14_cv_not_in_folder", lang),
    "srv.s14_not_a_web_link": lambda lang: i18n.t("srv.s14_not_a_web_link", lang),
    "srv.s14_paste_job_link": lambda lang: i18n.t("srv.s14_paste_job_link", lang),
    "srv.s14_paste_firm_page": lambda lang: i18n.t("srv.s14_paste_firm_page", lang),
    "srv.s14_not_a_web_address": lambda lang: i18n.t("srv.s14_not_a_web_address", lang),
    "srv.s14_no_searches_yet": lambda lang: i18n.t("srv.s14_no_searches_yet", lang),
    "srv.s14_site_not_searchable": lambda lang: i18n.t("srv.s14_site_not_searchable", lang),
    "srv.s14_say_which_job": lambda lang: i18n.t("srv.s14_say_which_job", lang),
    "srv.s14_version_not_there": lambda lang: i18n.t("srv.s14_version_not_there", lang),
    "srv.s14_only_one_version": lambda lang: i18n.t("srv.s14_only_one_version", lang),
    "srv.s14_city_not_in_list": lambda lang: i18n.t("srv.s14_city_not_in_list", lang),
    "srv.s14_city_already_yours": lambda lang: i18n.t("srv.s14_city_already_yours", lang),
    "srv.s14_type_three_chars": lambda lang: i18n.t("srv.s14_type_three_chars", lang),
    "srv.s14_site_not_watched": lambda lang: i18n.t("srv.s14_site_not_watched", lang),
    "srv.s14_person_gone": lambda lang: i18n.t("srv.s14_person_gone", lang),
    "srv.s14_choose_backup_zip": lambda lang: i18n.t("srv.s14_choose_backup_zip", lang),
    "srv.choose_your_cv": lambda lang: i18n.t("srv.choose_your_cv", lang),
    "srv.type_your_name_so_job": lambda lang: i18n.t("srv.type_your_name_so_job", lang),
    "srv.save_my_name": lambda lang: i18n.t("srv.save_my_name", lang),
    "srv.something_you_typed_could_not": lambda lang: i18n.t("srv.something_you_typed_could_not", lang),
    "srv.try_again": lambda lang: i18n.t("srv.try_again", lang),
    "srv.choose_free_or_apify": lambda lang: i18n.t("srv.choose_free_or_apify", lang),
    "srv.setup_pause_not_saved": lambda lang: i18n.t("srv.setup_pause_not_saved", lang),
    "srv.back_to_the_start": lambda lang: i18n.t("srv.back_to_the_start", lang),
    "srv.type_the_town_and_the": lambda lang: i18n.t("srv.type_the_town_and_the", lang),
    "srv.save_my_places": lambda lang: i18n.t("srv.save_my_places", lang),
    "srv.choose_one_of_the_three": lambda lang: i18n.t("srv.choose_one_of_the_three", lang),
    "srv.choose": lambda lang: i18n.t("srv.choose", lang),
    "srv.job_finder_can_install_ollama": lambda lang: i18n.t("srv.job_finder_can_install_ollama", lang),
    "srv.check_my_pc": lambda lang: i18n.t("srv.check_my_pc", lang),
    "srv.paste_the_key_first": lambda lang: i18n.t("srv.paste_the_key_first", lang),
    "srv.test_the_key": lambda lang: i18n.t("srv.test_the_key", lang),
    "srv.the_key_works_but_windows": lambda lang: i18n.t("srv.the_key_works_but_windows", lang),
    "srv.the_search_cannot_start_from": lambda lang: i18n.t("srv.the_search_cannot_start_from", lang),
    "srv.open_job_finder": lambda lang: i18n.t("srv.open_job_finder", lang),
    "srv.the_free_search_is_not": lambda lang: i18n.t("srv.the_free_search_is_not", lang),
    "srv.a_search_is_already_running": lambda lang: i18n.t("srv.a_search_is_already_running", lang),
    "srv.check_again": lambda lang: i18n.t("srv.check_again", lang),
    "srv.the_password_works_but_windows": lambda lang: i18n.t("srv.the_password_works_but_windows", lang),
    "srv.test_again": lambda lang: i18n.t("srv.test_again", lang),
    "srv.microsoft_accepted_the_sign_in": lambda lang: i18n.t("srv.microsoft_accepted_the_sign_in", lang),
    "srv.connect": lambda lang: i18n.t("srv.connect", lang),
    "srv.paste_the_token_first": lambda lang: i18n.t("srv.paste_the_token_first", lang),
    "srv.test_the_token_free": lambda lang: i18n.t("srv.test_the_token_free", lang),
    "srv.read_the_terms_warning_and": lambda lang: i18n.t("srv.read_the_terms_warning_and", lang),
    "srv.the_token_works_but_windows": lambda lang: i18n.t("srv.the_token_works_but_windows", lang),
    "srv.say_which_task_you_are": lambda lang: i18n.t("srv.say_which_task_you_are", lang),
    "srv.choose_a_task": lambda lang: i18n.t("srv.choose_a_task", lang),
    "srv.choose_one_of_the_four": lambda lang: i18n.t("srv.choose_one_of_the_four", lang),
    "srv.choose_a_direction": lambda lang: i18n.t("srv.choose_a_direction", lang),
    "srv.stored_in_windows_credential_manager": lambda lang: i18n.t("srv.stored_in_windows_credential_manager", lang),
    "srv.connected_job_finder_can_read": lambda lang: i18n.t("srv.connected_job_finder_can_read", lang),
    "srv.saved_nothing_has_run_and": lambda lang: i18n.t("srv.saved_nothing_has_run_and", lang),
    "srv.yes_recorded_for_this_one": lambda lang: i18n.t("srv.yes_recorded_for_this_one", lang),
    "srv.not_the_downloads_folder_it": lambda lang: i18n.t("srv.not_the_downloads_folder_it", lang),
    "srv.that_folder_was_not_found": lambda lang: i18n.t("srv.that_folder_was_not_found", lang),
    "srv.that_folder_or_export_file": lambda lang: i18n.t("srv.that_folder_or_export_file", lang),
    "srv.also_called": lambda lang: i18n.t("srv.also_called", lang),
    "srv.no_adverts_to_preview_yet": lambda lang: i18n.t("srv.no_adverts_to_preview_yet", lang),
    "srv.shown_of_the_checked_adverts": lambda lang: i18n.t("srv.shown_of_the_checked_adverts", lang),
    "srv.no_role_found_put_a": lambda lang: i18n.t("srv.no_role_found_put_a", lang),
    "srv.this_key_works_nothing_was": lambda lang: i18n.t("srv.this_key_works_nothing_was", lang),
    "srv.free_sources_only_it_never": lambda lang: i18n.t("srv.free_sources_only_it_never", lang),
    "srv.the_token_works_nothing_was": lambda lang: i18n.t("srv.the_token_works_nothing_was", lang),
    "srv.no_mail_server_is_set": lambda lang: i18n.t("srv.no_mail_server_is_set", lang),
    "srv.choose_a_provider": lambda lang: i18n.t("srv.choose_a_provider", lang),
    "srv.the_application_client_id_is": lambda lang: i18n.t("srv.the_application_client_id_is", lang),
    "srv.check_the_app_id": lambda lang: i18n.t("srv.check_the_app_id", lang),
    "srv.mail_provider_kind_is_not": lambda lang: i18n.t("srv.mail_provider_kind_is_not", lang),
    "srv.skip_mail": lambda lang: i18n.t("srv.skip_mail", lang),
    "srv.no_folder_is_set_type": lambda lang: i18n.t("srv.no_folder_is_set_type", lang),
    "srv.choose_a_folder": lambda lang: i18n.t("srv.choose_a_folder", lang),
    "srv.that_folder_was_not_found_2": lambda lang: i18n.t("srv.that_folder_was_not_found_2", lang),
    "srv.check_the_folder": lambda lang: i18n.t("srv.check_the_folder", lang),
    "srv.no_internet_connection": lambda lang: i18n.t("srv.no_internet_connection", lang),
    "srv.job_finder_is_not_signed": lambda lang: i18n.t("srv.job_finder_is_not_signed", lang),
    "srv.microsoft_refused_the_saved_sign": lambda lang: i18n.t("srv.microsoft_refused_the_saved_sign", lang),
    "srv.microsoft_is_busy_try_again": lambda lang: i18n.t("srv.microsoft_is_busy_try_again", lang),
    "srv.microsoft_could_not_read_the": lambda lang: i18n.t("srv.microsoft_could_not_read_the", lang),
    "srv.microsoft_sent_an_unexpected_address": lambda lang: i18n.t("srv.microsoft_sent_an_unexpected_address", lang),
    "srv.microsoft_sent_something_job_finder": lambda lang: i18n.t("srv.microsoft_sent_something_job_finder", lang),
    "srv.no_app_password_is_saved": lambda lang: i18n.t("srv.no_app_password_is_saved", lang),
    "srv.enter_the_app_password": lambda lang: i18n.t("srv.enter_the_app_password", lang),
    "srv.the_server_cannot_take_that": lambda lang: i18n.t("srv.the_server_cannot_take_that", lang),
    "srv.check_the_app_password": lambda lang: i18n.t("srv.check_the_app_password", lang),
    "srv.the_folder_folder_could_not": lambda lang: i18n.t("srv.the_folder_folder_could_not", lang),
    "srv.choose_the_folder": lambda lang: i18n.t("srv.choose_the_folder", lang),
    "srv.the_connection_to_the_mail": lambda lang: i18n.t("srv.the_connection_to_the_mail", lang),
    "srv.the_mail_server_could_not": lambda lang: i18n.t("srv.the_mail_server_could_not", lang),
    "srv.the_mail_server_could_not_2": lambda lang: i18n.t("srv.the_mail_server_could_not_2", lang),
    "srv.microsoft_does_not_know_this": lambda lang: i18n.t("srv.microsoft_does_not_know_this", lang),
    "srv.in_your_app_s_authentication": lambda lang: i18n.t("srv.in_your_app_s_authentication", lang),
    "srv.connect_again": lambda lang: i18n.t("srv.connect_again", lang),
    "srv.your_organisation_does_not_allow": lambda lang: i18n.t("srv.your_organisation_does_not_allow", lang),
    "srv.the_code_ran_out_after": lambda lang: i18n.t("srv.the_code_ran_out_after", lang),
    "srv.you_pressed_no_at_microsoft": lambda lang: i18n.t("srv.you_pressed_no_at_microsoft", lang),
    "srv.microsoft_did_not_accept_the": lambda lang: i18n.t("srv.microsoft_did_not_accept_the", lang),
    "srv.microsoft_did_not_give_a": lambda lang: i18n.t("srv.microsoft_did_not_give_a", lang),
    "srv.microsoft_did_not_give_a_2": lambda lang: i18n.t("srv.microsoft_did_not_give_a_2", lang),
    "srv.there_is_no_sign_in": lambda lang: i18n.t("srv.there_is_no_sign_in", lang),
    "srv.the_mail_server_refused_the": lambda lang: i18n.t("srv.the_mail_server_refused_the", lang),
    "srv.data_bad_request": lambda lang: i18n.t("srv.data_bad_request", lang),
    "srv.data_close": lambda lang: i18n.t("srv.data_close", lang),
    "srv.data_nothing_changed": lambda lang: i18n.t("srv.data_nothing_changed", lang),
    "srv.data_bad_file": lambda lang: i18n.t("srv.data_bad_file", lang),
    "srv.data_file_not_chosen_here": lambda lang: i18n.t("srv.data_file_not_chosen_here", lang),
    "srv.data_version_gone": lambda lang: i18n.t("srv.data_version_gone", lang),
    "srv.data_browser_data_failed": lambda lang: i18n.t("srv.data_browser_data_failed", lang),
    "srv.data_not_confirmed_dialog": lambda lang: i18n.t("srv.data_not_confirmed_dialog", lang),
    "srv.data_not_confirmed": lambda lang: i18n.t("srv.data_not_confirmed", lang),
    "srv.data_search_stop_first": lambda lang: i18n.t("srv.data_search_stop_first", lang),
    "srv.data_nothing_deleted_why": lambda lang: i18n.t("srv.data_nothing_deleted_why", lang),
    "srv.data_nothing_to_undo_30": lambda lang: i18n.t("srv.data_nothing_to_undo_30", lang),
    "srv.data_search_wait_undo": lambda lang: i18n.t("srv.data_search_wait_undo", lang),
    "srv.data_putting_back_stopped": lambda lang: i18n.t("srv.data_putting_back_stopped", lang),
    "srv.data_data_back": lambda lang: i18n.t("srv.data_data_back", lang),
    "srv.data_version_newer": lambda lang: i18n.t("srv.data_version_newer", lang),
    "srv.data_version_unreadable": lambda lang: i18n.t("srv.data_version_unreadable", lang),
    "srv.data_version_same": lambda lang: i18n.t("srv.data_version_same", lang),
    "srv.data_settings_put_back": lambda lang: i18n.t("srv.data_settings_put_back", lang),
    "srv.data_keys_never_put_back": lambda lang: i18n.t("srv.data_keys_never_put_back", lang),
    "srv.data_setting_same": lambda lang: i18n.t("srv.data_setting_same", lang),
    "srv.data_setting_put_back": lambda lang: i18n.t("srv.data_setting_put_back", lang),
    "srv.data_nothing_to_undo": lambda lang: i18n.t("srv.data_nothing_to_undo", lang),
    "srv.data_put_back_as_was": lambda lang: i18n.t("srv.data_put_back_as_was", lang),
    "srv.data_nothing_changed_why": lambda lang: i18n.t("srv.data_nothing_changed_why", lang),
    "srv.data_upgrade_undone": lambda lang: i18n.t("srv.data_upgrade_undone", lang),
    "srv.data_backup_not_zip": lambda lang: i18n.t("srv.data_backup_not_zip", lang),
    "srv.data_backup_no_list": lambda lang: i18n.t("srv.data_backup_no_list", lang),
    "srv.data_backup_damaged": lambda lang: i18n.t("srv.data_backup_damaged", lang),
    "srv.data_backup_newer": lambda lang: i18n.t("srv.data_backup_newer", lang),
    "srv.data_backup_locked": lambda lang: i18n.t("srv.data_backup_locked", lang),
    "srv.data_backup_unreadable": lambda lang: i18n.t("srv.data_backup_unreadable", lang),
    "srv.data_backup_stopped": lambda lang: i18n.t("srv.data_backup_stopped", lang),
    "srv.data_backup_search_wait": lambda lang: i18n.t("srv.data_backup_search_wait", lang),
    "srv.data_backup_too_big": lambda lang: i18n.t("srv.data_backup_too_big", lang),
    "srv.data_restore_nothing_to_add": lambda lang: i18n.t("srv.data_restore_nothing_to_add", lang),
    "srv.data_restore_stopped": lambda lang: i18n.t("srv.data_restore_stopped", lang),
    "srv.data_restore_nothing_put_back": lambda lang: i18n.t("srv.data_restore_nothing_put_back", lang),
    "srv.data_restore_running": lambda lang: i18n.t("srv.data_restore_running", lang),
    "srv.data_restore_putback_stopped": lambda lang: i18n.t("srv.data_restore_putback_stopped", lang),
    "srv.data_restore_put_back_before": lambda lang: i18n.t("srv.data_restore_put_back_before", lang),
    "srv.data_trash_cannot_undo": lambda lang: i18n.t("srv.data_trash_cannot_undo", lang),
    "srv.data_trash_not_there": lambda lang: i18n.t("srv.data_trash_not_there", lang),
    "srv.data_trash_deleted": lambda lang: i18n.t("srv.data_trash_deleted", lang),
    "srv.data_trash_emptied": lambda lang: i18n.t("srv.data_trash_emptied", lang),
    "srv.data_backup_search_running": lambda lang: i18n.t("srv.data_backup_search_running", lang),
    "srv.data_backup_folder_missing": lambda lang: i18n.t("srv.data_backup_folder_missing", lang),
    "srv.data_backup_not_made": lambda lang: i18n.t("srv.data_backup_not_made", lang),
    "srv.data_backup_not_ours": lambda lang: i18n.t("srv.data_backup_not_ours", lang),
    "srv.data_backup_unsafe_name": lambda lang: i18n.t("srv.data_backup_unsafe_name", lang),
    "srv.data_backup_damaged_one": lambda lang: i18n.t("srv.data_backup_damaged_one", lang),
    "srv.data_backup_other_profile": lambda lang: i18n.t("srv.data_backup_other_profile", lang),
    "srv.data_backup_not_readable": lambda lang: i18n.t("srv.data_backup_not_readable", lang),
    "srv.data_backup_would_add": lambda lang: i18n.t("srv.data_backup_would_add", lang),
    "srv.data_backup_choose_mode": lambda lang: i18n.t("srv.data_backup_choose_mode", lang),
    "srv.data_backup_restore_search": lambda lang: i18n.t("srv.data_backup_restore_search", lang),
    "srv.data_backup_nothing_missing": lambda lang: i18n.t("srv.data_backup_nothing_missing", lang),
    "srv.data_emp_nothing_to_watch": lambda lang: i18n.t("srv.data_emp_nothing_to_watch", lang),
    "srv.data_emp_gone": lambda lang: i18n.t("srv.data_emp_gone", lang),
    "srv.data_emp_bad_name": lambda lang: i18n.t("srv.data_emp_bad_name", lang),
    "srv.data_emp_trash_gone": lambda lang: i18n.t("srv.data_emp_trash_gone", lang),
    "srv.data_emp_fault": lambda lang: i18n.t("srv.data_emp_fault", lang),
    "srv.data_tr_not_in_list": lambda lang: i18n.t("srv.data_tr_not_in_list", lang),
    "srv.data_tr_item_gone": lambda lang: i18n.t("srv.data_tr_item_gone", lang),
    "srv.data_tr_cannot_do": lambda lang: i18n.t("srv.data_tr_cannot_do", lang),
    "srv.data_tr_file_unreadable": lambda lang: i18n.t("srv.data_tr_file_unreadable", lang),
    "srv.data_tr_words_unreadable": lambda lang: i18n.t("srv.data_tr_words_unreadable", lang),
    "srv.data_tr_settings_unreadable": lambda lang: i18n.t("srv.data_tr_settings_unreadable", lang),
    "srv.data_restored_replace": lambda lang: i18n.t("srv.data_restored_replace", lang),
    "srv.data_restored_add": lambda lang: i18n.t("srv.data_restored_add", lang),
    "srv.data_restored_files": lambda lang: i18n.t("srv.data_restored_files", lang),
    "srv.data_restore_part_way": lambda lang: i18n.t("srv.data_restore_part_way", lang),
    "srv.data_btn_write_it": lambda lang: i18n.t("srv.data_btn_write_it", lang),
    "srv.data_btn_shorten_it": lambda lang: i18n.t("srv.data_btn_shorten_it", lang),
    "srv.data_btn_pick_a_date": lambda lang: i18n.t("srv.data_btn_pick_a_date", lang),
    "srv.data_btn_choose_one": lambda lang: i18n.t("srv.data_btn_choose_one", lang),
    "srv.data_btn_write_the_name": lambda lang: i18n.t("srv.data_btn_write_the_name", lang),
    "srv.data_ollama_not_running": lambda lang: i18n.t("srv.data_ollama_not_running", lang),
    "srv.data_ollama_not_installed": lambda lang: i18n.t("srv.data_ollama_not_installed", lang),
    "srv.data_ollama_running": lambda lang: i18n.t("srv.data_ollama_running", lang),
    "srv.data_btn_ollama_page": lambda lang: i18n.t("srv.data_btn_ollama_page", lang),
    "srv.data_btn_continue_no_ai": lambda lang: i18n.t("srv.data_btn_continue_no_ai", lang),
    "srv.data_model_ready": lambda lang: i18n.t("srv.data_model_ready", lang),
    "srv.data_model_no_space": lambda lang: i18n.t("srv.data_model_no_space", lang),
    "srv.data_model_not_downloaded": lambda lang: i18n.t("srv.data_model_not_downloaded", lang),
    "srv.data_btn_download_model": lambda lang: i18n.t("srv.data_btn_download_model", lang),
    "srv.data_speed_unknown": lambda lang: i18n.t("srv.data_speed_unknown", lang),
    "srv.data_speed_about": lambda lang: i18n.t("srv.data_speed_about", lang),
    "srv.data_backup_would_add_tail": lambda lang: i18n.t("srv.data_backup_would_add_tail", lang),
    "srv.data_data_moved_a": lambda lang: i18n.t("srv.data_data_moved_a", lang),
    "srv.data_data_moved_b": lambda lang: i18n.t("srv.data_data_moved_b", lang),
    "srv.s14_not_found_pc": lambda lang: i18n.t("srv.s14_not_found_pc", lang),
    "srv.s14_install_for_me": lambda lang: i18n.t("srv.s14_install_for_me", lang),
    "srv.s14_install_model_btn": lambda lang: i18n.t("srv.s14_install_model_btn", lang),
    "srv.s14_how_python": lambda lang: i18n.t("srv.s14_how_python", lang),
    "srv.s14_how_packages": lambda lang: i18n.t("srv.s14_how_packages", lang),
    "srv.s14_how_model": lambda lang: i18n.t("srv.s14_how_model", lang),
    "srv.s14_windows_may_ask": lambda lang: i18n.t("srv.s14_windows_may_ask", lang),
    "srv.s14_model_downloads": lambda lang: i18n.t("srv.s14_model_downloads", lang),
    "srv.s14_venv_only": lambda lang: i18n.t("srv.s14_venv_only", lang),
    "srv.s14_speed_not_measured": lambda lang: i18n.t("srv.s14_speed_not_measured", lang),
    "srv.s14_ms_step1": lambda lang: i18n.t("srv.s14_ms_step1", lang),
    "srv.s14_ms_step2": lambda lang: i18n.t("srv.s14_ms_step2", lang),
    "srv.s14_ms_step3": lambda lang: i18n.t("srv.s14_ms_step3", lang),
    "srv.s14_ms_step4": lambda lang: i18n.t("srv.s14_ms_step4", lang),
    "srv.s14_ms_step5": lambda lang: i18n.t("srv.s14_ms_step5", lang),
    "srv.s14_ms_step6": lambda lang: i18n.t("srv.s14_ms_step6", lang),
    "srv.s14_task_one_application": lambda lang: i18n.t("srv.s14_task_one_application", lang),
    "srv.s14_outcomes_shown_from": lambda lang: i18n.t("srv.s14_outcomes_shown_from", lang),
    "srv.s14_outcomes_shown_from_one": lambda lang: i18n.t("srv.s14_outcomes_shown_from_one", lang),
    "srv.s14_key_test_logged": lambda lang: i18n.t("srv.s14_key_test_logged", lang),
    "srv.s14_not_known_yet": lambda lang: i18n.t("srv.s14_not_known_yet", lang),
    "srv.s14_e9_backup_cut_short": lambda lang: i18n.t("srv.s14_e9_backup_cut_short", lang),
    "srv.s14_e9_marks_not_saved": lambda lang: i18n.t("srv.s14_e9_marks_not_saved", lang),
    "srv.s14_e9_marks_unreadable": lambda lang: i18n.t("srv.s14_e9_marks_unreadable", lang),
    "srv.s14_e9_marks_cannot_write": lambda lang: i18n.t("srv.s14_e9_marks_cannot_write", lang),
    "srv.s14_e9_cannot_read_link": lambda lang: i18n.t("srv.s14_e9_cannot_read_link", lang),
    "srv.no_source_returned_adverts": lambda lang: i18n.t("srv.no_source_returned_adverts", lang),
    "srv.s14_ms_warning_a": lambda lang: i18n.t("srv.s14_ms_warning_a", lang),
    "srv.s14_ms_warning_b": lambda lang: i18n.t("srv.s14_ms_warning_b", lang),
    "srv.s14_ms_warning_c": lambda lang: i18n.t("srv.s14_ms_warning_c", lang),
    "srv.s14_gmail_refused_a": lambda lang: i18n.t("srv.s14_gmail_refused_a", lang),
    "srv.s14_gmail_refused_b": lambda lang: i18n.t("srv.s14_gmail_refused_b", lang),
    "srv.s14_gmail_refused_c": lambda lang: i18n.t("srv.s14_gmail_refused_c", lang),
    "srv.s14_gmail_refused_d": lambda lang: i18n.t("srv.s14_gmail_refused_d", lang),
    "srv.s14_how_browser_a": lambda lang: i18n.t("srv.s14_how_browser_a", lang),
    "srv.s14_how_browser_b": lambda lang: i18n.t("srv.s14_how_browser_b", lang),
    "srv.s14_how_browser_c": lambda lang: i18n.t("srv.s14_how_browser_c", lang),
    "srv.s14_how_ollama_a": lambda lang: i18n.t("srv.s14_how_ollama_a", lang),
    "srv.s14_how_ollama_b": lambda lang: i18n.t("srv.s14_how_ollama_b", lang),
    "srv.s14_no_browser_a": lambda lang: i18n.t("srv.s14_no_browser_a", lang),
    "srv.s14_no_browser_b": lambda lang: i18n.t("srv.s14_no_browser_b", lang),
    "srv.no_employer_name": lambda lang: i18n.t("srv.no_employer_name", lang),
    "srv.words_must_be_list": lambda lang: i18n.t("srv.words_must_be_list", lang),
    "srv.run_a_search": lambda lang: i18n.t("srv.run_a_search", lang),
    "srv.job_not_in_search": lambda lang: i18n.t("srv.job_not_in_search", lang),
    "srv.paid_li_off": lambda lang: i18n.t("srv.paid_li_off", lang),
    "srv.report_not_there": lambda lang: i18n.t("srv.report_not_there", lang),
    "srv.choose_a_job": lambda lang: i18n.t("srv.choose_a_job", lang),
    "srv.no_source_answered": lambda lang: i18n.t("srv.no_source_answered", lang),
    "srv.job_gone_run_search": lambda lang: i18n.t("srv.job_gone_run_search", lang),
}


def _patterns():
    """[(compiled English pattern, key)] from the reference catalogue's srv.* rows; a {name} in the English text matches any text."""
    out = []
    for k, text in i18n.load(i18n.REFERENCE).items():
        if k in _SAY and isinstance(text, str):
            rx = "".join("(?P<%s>.+?)" % m.group(1) if m else re.escape(part) for part, m in _split(text))
            out.append((re.compile("^" + rx + "$", re.S), k))
    return out


def _split(text):
    pos = 0
    for m in re.finditer(r"\{(\w+)\}", text):
        yield text[pos:m.start()], None
        yield "", m
        pos = m.end()
    yield text[pos:], None


_CACHE = []


def localise(answer, lang):
    """The answer with its message / button / note said in `lang`; the same answer when `lang` is the reference or a sentence has no row."""
    if not isinstance(answer, dict) or lang == i18n.REFERENCE:
        return answer
    if not _CACHE:
        _CACHE.append(_patterns())
    out = dict(answer)
    for k, v in out.items():                        # nested answers ({"ollama": {message, button}}, lists of cards) are said the same way
        if isinstance(v, dict):
            out[k] = localise(v, lang)
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            out[k] = [localise(x, lang) for x in v]
    for f in LISTS:                                 # a list of sentences (the Outlook steps), each said on its own
        v = out.get(f)
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            out[f] = [_one(x, lang) or _by_sentence(x, lang) for x in v]
    for f in FIELDS:
        v = out.get(f)
        if not isinstance(v, str) or not v:
            continue
        for rx, k in _CACHE[0]:
            m = rx.match(v)
            if m:
                out[f] = _SAY[k](lang) if not m.groupdict() else _fill(i18n.t(k, lang), m.groupdict())
                break
        else:
            out[f] = _by_sentence(v, lang)
    return out


def _one(v, lang):
    for rx, k in _CACHE[0]:
        m = rx.match(v)
        if m:
            return _SAY[k](lang) if not m.groupdict() else _fill(i18n.t(k, lang), m.groupdict())
    return None


def _by_sentence(v, lang):
    """A text built from two or more catalogue sentences ("A. B."): each sentence said in `lang`; the text as it is when one of them has no row."""
    parts = re.split(r"(?<=\.) (?=[A-Z])", v)
    if len(parts) < 2:
        return v
    said = [_one(p, lang) for p in parts]
    return " ".join(said) if all(said) else v


_BOOK = {}


def _book(lang):
    """{English text: its Swedish} for the wizard's copy file: packs/wizard_copy.<lang>.json plus the catalogue rows that already say the same English (srv.* first)."""
    if lang not in _BOOK:
        table = {}
        try:
            ref, got = i18n.load(i18n.REFERENCE), i18n.load(lang)
            for srv_first in (True, False):          # the srv.* rows first (they were made from these packs), then any other row that says the same English
                for k, text in ref.items():
                    if k.startswith("srv.") is srv_first and isinstance(text, str) and isinstance(got.get(k), str) and got[k] != text:
                        table.setdefault(text, got[k])
            import json
            from pathlib import Path
            f = Path(__file__).resolve().parent.parent / "packs" / ("wizard_copy.%s.json" % lang)
            if f.is_file():
                table.update(json.loads(f.read_text(encoding="utf-8-sig")).get("phrases") or {})
        except Exception as e:       # noqa: BLE001 - no Swedish for the copy is English, never a broken wizard
            errlog.warn("server_words._book", e, "The program carried on with a default.")
            table = {}
        _BOOK[lang] = table
    return _BOOK[lang]


def localise_copy(node, lang):
    """The wizard's copy tree (packs/wizard_copy.json as /api/setup/copy serves it) with every sentence said in `lang`; ids, codes and anything without a row stay as they are."""
    if lang == i18n.REFERENCE:
        return node
    table = _book(lang)
    test_language = lang == i18n.PLOC          # the made-up test language: every sentence comes out marked, so a route that serves a sentence not through here is found (audit 14)

    def walk(x):
        if isinstance(x, str):
            if test_language:
                return i18n.mark(x) if len(re.findall(r"[A-Za-z']+", x)) >= 3 and " " in x.strip() else x
            return table.get(x, x)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {k: (v if k in ("id", "code") else walk(v)) for k, v in x.items()}
        return x
    return walk(node)


def _fill(text, values):
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), text)
