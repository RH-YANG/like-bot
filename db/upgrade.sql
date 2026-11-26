-- 이번에 적용할 스키마 변경. 다음 변경 때 내용을 덮어쓴다(지난 변경은 Git 이력으로 확인)
-- 적용(프로젝트 루트, Git Bash 등):
--   docker exec -i lbt-db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/upgrade.sql

BEGIN;

-- 인스타그램: 원본 게시글에 좋아요를 누른 사람을 대상으로 삼는다
ALTER TABLE targeting_set
    ADD COLUMN source_post_url character varying;

COMMIT;
