from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.ticket import Ticket, TicketStatus
from app.models.form_schema import FormSchema
from app.schemas.ticket import TicketCreate, TicketRead
from app.services.schema_service import SchemaValidationService
from app.services.notification_service import NotificationService
from jsonschema import ValidationError

router = APIRouter(prefix="/tickets", tags=["tickets"])

@router.post("/", response_model=TicketRead)
async def create_ticket(
    ticket_in: TicketCreate, 
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    # 1. Find the latest schema for this company and logic
    # Assume 'schema_type' is implied as 'TICKET' for now, or derived from ticket_type logic if needed.
    # For simplicity, we just look for 'TICKET' schema type for the company.
    
    result = await db.execute(
        select(FormSchema)
        .where(FormSchema.company_id == ticket_in.company_id)
        .where(FormSchema.schema_type == "TICKET")
        .order_by(FormSchema.version.desc())
    )
    schema_obj = result.scalars().first()
    
    if not schema_obj:
        raise HTTPException(status_code=400, detail="No Form Schema defined for this company. Cannot validate.")

    # 2. Validate Data
    try:
        SchemaValidationService.validate_data(ticket_in.form_data, schema_obj.json_schema)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=f"Validation Error: {e.message}")

    # 3. Create Ticket
    new_ticket = Ticket(
        company_id=ticket_in.company_id,
        ticket_type=ticket_in.ticket_type,
        form_data=ticket_in.form_data,
        status=TicketStatus.NEW.value
    )
    db.add(new_ticket)
    await db.commit()
    await db.refresh(new_ticket)
    
    # 4. Trigger background Task
    background_tasks.add_task(NotificationService.send_ticket_notification, str(new_ticket.id))
    
    return new_ticket
