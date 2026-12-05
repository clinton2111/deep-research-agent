-- Matches langgraph-checkpoint-postgres migrations 0 through 9.
-- Keep checkpoint_migrations aligned with the installed package before upgrading it.

create table public.checkpoint_migrations (
    v integer primary key
);

create table public.checkpoints (
    thread_id text not null,
    checkpoint_ns text not null default '',
    checkpoint_id text not null,
    parent_checkpoint_id text,
    type text,
    checkpoint jsonb not null,
    metadata jsonb not null default '{}',
    primary key (thread_id, checkpoint_ns, checkpoint_id)
);

create table public.checkpoint_blobs (
    thread_id text not null,
    checkpoint_ns text not null default '',
    channel text not null,
    version text not null,
    type text not null,
    blob bytea,
    primary key (thread_id, checkpoint_ns, channel, version)
);

create table public.checkpoint_writes (
    thread_id text not null,
    checkpoint_ns text not null default '',
    checkpoint_id text not null,
    task_id text not null,
    idx integer not null,
    channel text not null,
    type text,
    blob bytea not null,
    task_path text not null default '',
    primary key (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

create index checkpoints_thread_id_idx on public.checkpoints (thread_id);
create index checkpoint_blobs_thread_id_idx on public.checkpoint_blobs (thread_id);
create index checkpoint_writes_thread_id_idx on public.checkpoint_writes (thread_id);

-- The checkpointer reads the latest version and runs only newer package migrations.
insert into public.checkpoint_migrations (v)
select generate_series(0, 9);

-- These tables contain graph state. Only direct database connections use them.
alter table public.checkpoint_migrations enable row level security;
alter table public.checkpoints enable row level security;
alter table public.checkpoint_blobs enable row level security;
alter table public.checkpoint_writes enable row level security;
