-- Six property layouts for one source statistical area in the latest quarter.
select rental_area, rental_region, property_type, bedrooms, quarter,
       lease_count, median_rent, previous_year_rent, yoy_change_pct
from {{ ref('mart_rent_trends') }}
where rental_area = 'Carlton-Parkville'
  and quarter = (select max(quarter) from {{ ref('mart_rent_trends') }})
order by property_type, bedrooms;

-- Largest published annual changes for two-bedroom flats in the latest period.
-- A 30-lease threshold is an illustrative analysis filter, not a source rule.
select rental_area, rental_region, quarter, lease_count,
       median_rent, previous_year_rent, yoy_change_pct
from {{ ref('mart_rent_trends') }}
where property_type = 'flat'
  and bedrooms = 2
  and quarter = (select max(quarter) from {{ ref('mart_rent_trends') }})
  and lease_count >= 30
  and yoy_change_pct is not null
order by yoy_change_pct desc, rental_area
limit 10;

-- Missing-data coverage for each layout in the latest reporting quarter.
select property_type, bedrooms, count(*) as statistical_areas,
       count(median_rent) as areas_with_published_rent,
       count(*) filter (where median_rent is null) as areas_with_missing_rent,
       round(
           100.0 * count(*) filter (where median_rent is null)
           / nullif(count(*), 0),
           2
       ) as missing_rent_pct
from {{ ref('mart_rent_trends') }}
where quarter = (select max(quarter) from {{ ref('mart_rent_trends') }})
group by property_type, bedrooms
order by property_type, bedrooms;
