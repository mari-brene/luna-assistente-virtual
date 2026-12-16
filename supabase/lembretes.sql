-- Tabelas da Luna no Supabase.
-- Rode no SQL Editor (pode rodar de novo a cada atualização: é tudo idempotente).

-- ------------------------------------------------------------------ lembretes
create table if not exists public.lembretes (
  id         bigint generated always as identity primary key,
  usuario    text        not null check (char_length(usuario) between 1 and 64),
  texto      text        not null check (char_length(texto) between 1 and 500),
  criado_em  timestamptz not null default now()
);

-- lembretes com hora marcada (a Luna avisa por notificação)
alter table public.lembretes add column if not exists quando  timestamptz;
alter table public.lembretes add column if not exists avisado boolean not null default false;

-- a Luna sempre busca "os lembretes do usuário X, em ordem"
create index if not exists lembretes_usuario_id_idx on public.lembretes (usuario, id);
-- e, a cada 30 s, "os que venceram e ainda não foram avisados"
create index if not exists lembretes_pendentes_idx on public.lembretes (quando) where not avisado;

-- ------------------------------------------------- inscrições de notificação
create table if not exists public.inscricoes_push (
  endpoint   text primary key check (char_length(endpoint) between 10 and 1000),
  usuario    text not null check (char_length(usuario) between 1 and 64),
  p256dh     text not null,
  auth       text not null,
  criado_em  timestamptz not null default now()
);
create index if not exists inscricoes_push_usuario_idx on public.inscricoes_push (usuario);

-- Permissão explícita para a API REST (a chave secret usa o papel service_role).
-- Necessária em projetos que não expõem tabelas novas automaticamente.
grant usage on schema public to service_role;
grant select, insert, update, delete on public.lembretes to service_role;
grant usage, select on sequence public.lembretes_id_seq to service_role;
grant select, insert, update, delete on public.inscricoes_push to service_role;

-- RLS ligado e SEM policies: anon/publishable não leem nem gravam nada.
-- Só a API da Luna, com a chave secret (que ignora RLS), acessa as tabelas.
alter table public.lembretes enable row level security;
alter table public.inscricoes_push enable row level security;
