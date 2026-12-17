-- Connector approvals remember where the action would go, so it cannot run somewhere else if the connector is changed
-- while it waits (core/tools/connectors.py, destination()). One additive column; NULL for requests that have none.
ALTER TABLE action_approvals ADD COLUMN destination TEXT;
