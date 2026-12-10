select rental_area_id, property_type_id, quarter, count(*) as row_count
from {{ ref('fact_rent') }}
group by rental_area_id, property_type_id, quarter
having count(*) <> 1
