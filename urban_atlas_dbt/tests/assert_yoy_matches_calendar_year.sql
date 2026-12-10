-- Validate against source values, independently of the fact/dimension joins.
select trend.rental_area, trend.property_type, trend.bedrooms, trend.quarter
from {{ ref('mart_rent_trends') }} trend
join {{ source('raw_rental', 'stg_rent_v2') }} current_year
    on trend.rental_area = current_year.rental_area
    and trend.property_type = current_year.property_type
    and trend.bedrooms = current_year.bedrooms
    and trend.quarter = current_year.quarter
left join {{ source('raw_rental', 'stg_rent_v2') }} previous_year
    on current_year.rental_area = previous_year.rental_area
    and current_year.property_type = previous_year.property_type
    and current_year.bedrooms = previous_year.bedrooms
    and previous_year.quarter = current_year.quarter - interval '1 year'
where trend.previous_year_rent is distinct from previous_year.median_rent
   or trend.yoy_change_pct is distinct from round(
       100.0 * (current_year.median_rent - previous_year.median_rent)
       / nullif(previous_year.median_rent, 0),
       2
   )
