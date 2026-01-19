import jsonschema
from jsonschema import validate
from typing import Dict, Any

class SchemaValidationService:
    @staticmethod
    def validate_data(data: Dict[str, Any], schema: Dict[str, Any]):
        """
        Validates data against a specific JSON schema.
        Raises jsonschema.exceptions.ValidationError if invalid.
        """
        validate(instance=data, schema=schema)
