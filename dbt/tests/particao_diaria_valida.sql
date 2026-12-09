{{ config(severity='error') }}

with dia as (
    select ouvinte, artista, artist_credit_mbids, ouvido_utc, recebido_utc, publicado_utc
    from read_parquet({{ lista_parquet(var("arquivos_dia")) }})
),
linhas_invalidas as (
    select 'linha_invalida' as motivo, ouvinte, ouvido_utc
    from dia
    where ouvinte is null
       or ouvido_utc is null
       or cast(ouvido_utc as date) <> date '{{ var("dia_coleta") }}'
       or recebido_utc is null
       or publicado_utc is null
       or artist_credit_mbids is null
       or len(artist_credit_mbids) <> len(list_distinct(artist_credit_mbids))
       or len(list_filter(artist_credit_mbids, lambda x:
           try_cast(x as uuid) is null
           or try_cast(x as uuid) = '00000000-0000-0000-0000-000000000000'::uuid)) > 0
),
sem_identidade as (
    select 'particao_sem_artistas_identificaveis' as motivo, null::bigint as ouvinte, null::timestamp as ouvido_utc
    from dia
    having count(*) > 0
       and count_if(nullif(trim(artista), '') is not null or len(artist_credit_mbids) > 0) = 0
)
select * from linhas_invalidas
union all
select * from sem_identidade
