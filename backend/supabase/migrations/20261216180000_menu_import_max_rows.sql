-- T239 (flow 20261216-menu-excel QĐ-12): row cap of one sheet of an admin menu import file, read by the admin
-- backend with DAOAdminConfig.get_positive_int('menu_import_max_rows', 500) every time a file is checked.
insert into public.admin_settings (key, value, description)
values ('menu_import_max_rows', '500'::jsonb,
  'Maximum rows read from one sheet of a menu import file (admin). A larger file is refused before anything is saved.')
on conflict (key) do nothing;
