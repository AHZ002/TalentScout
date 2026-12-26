-- Install in the same Supabase project as the API after enabling Supabase Cron.
-- Each job runs with the permissions of the account scheduling it.
select cron.schedule(
    'talentscout-guest-cleanup',
    '*/5 * * * *',
    $cleanup$
    with expired as (
        delete from public.guest_workspaces
        where expires_at <= now()
        returning id
    )
    delete from auth.users u using expired e
    where u.id = e.id and u.is_anonymous is true;

    delete from public.guest_usage where starts_at < now() - interval '2 days';
    $cleanup$
);
