create table public.reports (
    id uuid primary key,
    question text not null,
    title text not null,
    content text not null,
    created_at timestamptz not null default now()
);

create index reports_created_at_idx
    on public.reports (created_at desc);

alter table public.reports enable row level security;
