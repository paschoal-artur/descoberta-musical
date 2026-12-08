with observados as (
    select artista, min(artist_credit_mbids) as ids
    from {{ ref('escutas_treino') }}
    where len(artist_credit_mbids) > 0 and nullif(artista, '') is not null
    group by artista
    having count(distinct artist_credit_mbids) = 1
)
select o.artista, o.ids
from observados o
left join {{ ref('nomes_mbid') }} n on o.ids[1] = n.mbid
where len(o.ids) > 1 or o.artista = lower(nfc_normalize(n.nome))
