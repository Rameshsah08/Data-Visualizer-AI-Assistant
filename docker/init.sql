-- Runs once, the first time the container starts (empty volume).
-- Writer: can create tables and insert, but cannot DROP, DELETE, ALTER or UPDATE.
CREATE USER 'ds_writer'@'%' IDENTIFIED BY 'writer_test_pw_1';
GRANT CREATE, INSERT, SELECT ON ai_data_assistant.* TO 'ds_writer'@'%';

-- Reader: can only SELECT.
CREATE USER 'ds_reader'@'%' IDENTIFIED BY 'reader_test_pw_1';
GRANT SELECT ON ai_data_assistant.* TO 'ds_reader'@'%';

FLUSH PRIVILEGES;
