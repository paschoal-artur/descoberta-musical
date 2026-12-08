with participantes as (
    select e.ouvinte, unnest(coalesce(nullif(e.artist_credit_mbids, []), c.ids)) as artista
    from {{ ref('escutas_treino') }} e
    left join {{ ref('creditos_por_nome') }} c on (case when len(e.artist_credit_mbids) = 0 then e.artista end) = c.artista
)
select ouvinte, artista, count(*) as total_escutas
from participantes
group by ouvinte, artista
