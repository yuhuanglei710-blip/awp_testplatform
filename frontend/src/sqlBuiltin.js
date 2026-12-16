export const battlePassTemplate = {
  template_id: 'builtin-battle-pass-daily-tier-v2',
  title: '战令每日档位调整（V2）',
  sql: `ROLLBACK;
SET @bp_user = 724459;
SET @bp_tier = 2;
SET @bp_goods = CASE @bp_tier
    WHEN 1 THEN 123
    WHEN 2 THEN 108
    WHEN 3 THEN 124
    WHEN 4 THEN 125
    ELSE NULL END;
START TRANSACTION;
SET @bp_cycle = (
    SELECT id FROM user_battle_pass_cycle
    WHERE user_id = @bp_user AND version = 2
    ORDER BY expire_time DESC, id DESC
    LIMIT 1
);
SELECT c.id, c.user_id, d.date, d.price_tier AS old_tier, d.goods_id AS old_goods_id
FROM user_battle_pass_cycle c
JOIN user_battle_pass_daily d ON d.cycle_record_id = c.id AND d.date = c.last_date
WHERE c.id = @bp_cycle AND c.user_id = @bp_user FOR UPDATE;
UPDATE user_battle_pass_daily d
JOIN user_battle_pass_cycle c ON c.id = d.cycle_record_id
SET d.price_tier = @bp_tier, d.goods_id = @bp_goods
WHERE c.id = @bp_cycle AND c.user_id = @bp_user AND c.version = 2
  AND c.is_pay = 0 AND d.date = c.last_date AND d.settled_at = 0
  AND @bp_tier IN (1,2,3,4) AND @bp_goods > 0
  AND NOT EXISTS (
    SELECT 1 FROM user_battle_pass_claim cl
    WHERE cl.user_id = c.user_id AND cl.version = 2
      AND cl.cycle_id = c.cycle_id AND cl.state = 'processing'
  );
SELECT ROW_COUNT() AS changed_rows;
COMMIT;
SELECT c.id, c.user_id, d.date, d.price_tier AS daily_tier, d.goods_id AS daily_goods_id
FROM user_battle_pass_cycle c
JOIN user_battle_pass_daily d ON d.cycle_record_id = c.id AND d.date = c.last_date
WHERE c.id = @bp_cycle AND c.user_id = @bp_user;`,
}
