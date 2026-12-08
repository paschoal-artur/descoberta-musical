with grafias as (
    select artist_credit_mbids[1] as mbid, artista_exibicao as nome,
           count(artist_credit_id) as creditos_identificados, count(*) as ocorrencias
    from {{ ref('escutas_treino') }}
    where len(artist_credit_mbids) = 1 and nullif(artista_exibicao, '') is not null
    group by mbid, nome
)
select mbid, nome
from grafias
qualify row_number() over (
    partition by mbid order by creditos_identificados desc, ocorrencias desc, nome
) = 1
