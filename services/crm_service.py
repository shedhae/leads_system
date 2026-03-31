from typing import List, Optional

from hubspot import HubSpot
from hubspot.crm.contacts import ApiException, SimplePublicObjectInput
from hubspot.crm.contacts.exceptions import NotFoundException

from config.config import settings
from models.lead import Lead


class CRMService:
    """
    A service for interacting with the HubSpot CRM.
    """

    def __init__(self):
        """
        Initializes the HubSpot client with the API key from settings.
        """
        try:
            self.client = HubSpot(api_key=settings.HUBSPOT_API_KEY)
            print("✅ CRMService initialized")
        except Exception as e:
            print(f"❌ Error initializing CRMService: {e}")
            self.client = None

    def get_contacts(self, limit: int = 50) -> List[Lead]:
        """
        Fetches a list of contacts from HubSpot and converts them to Lead models.
        """
        if not self.client:
            return []
            
        leads: List[Lead] = []
        properties = [
            "firstname", "lastname", "email", "company", "jobtitle",
            "phone", "industry", "website"
        ]
        try:
            response = self.client.crm.contacts.basic_api.get_page(
                limit=limit,
                properties=properties
            )
            for contact in response.results:
                props = contact.properties
                if not props.get("email"):
                    continue  # Skip contacts without an email

                full_name = f"{props.get('firstname', '')} {props.get('lastname', '')}".strip()
                
                lead = Lead(
                    full_name=full_name,
                    email=props.get("email"),
                    company_name=props.get("company"),
                    job_title=props.get("jobtitle"),
                    industry=props.get("industry"),
                    phone=props.get("phone"),
                    company_website=props.get("website"),
                    lead_source="CRM"
                )
                leads.append(lead)
            
            print(f"✅ Fetched {len(leads)} leads from CRM")
            return leads

        except ApiException as e:
            print(f"❌ Error fetching contacts from HubSpot: {e}")
            return []

    def get_contact_by_email(self, email: str) -> Optional[Lead]:
        """
        Searches for a contact by email in HubSpot and returns a Lead model.
        """
        if not self.client:
            return None

        try:
            # This is a simplified search. A more robust implementation
            # would handle multiple results or use a more specific search.
            contact_id = self.client.crm.contacts.basic_api.get_by_id(email, id_property="email").id
            contact = self.client.crm.contacts.basic_api.get_by_id(contact_id, properties=["firstname", "lastname", "email", "company"])
            
            props = contact.properties
            full_name = f"{props.get('firstname', '')} {props.get('lastname', '')}".strip()

            return Lead(
                full_name=full_name,
                email=props.get("email"),
                company_name=props.get("company"),
                lead_source="CRM"
            )
        except NotFoundException:
            return None
        except ApiException as e:
            print(f"❌ Error searching contact by email '{email}': {e}")
            return None

    def update_contact_status(self, email: str, status: str) -> bool:
        """
        Updates the 'lead_status' property for a contact in HubSpot.
        """
        if not self.client:
            return False
            
        try:
            # First, find the contact ID by email
            contact_id = self.client.crm.contacts.basic_api.get_by_id(email, id_property="email").id
            
            # Then, update the contact with the new status
            properties = {"lead_status": status}
            simple_public_object_input = SimplePublicObjectInput(properties=properties)
            self.client.crm.contacts.basic_api.update(
                contact_id=contact_id,
                simple_public_object_input=simple_public_object_input
            )
            print(f"✅ Updated status for {email} to '{status}'")
            return True
        except NotFoundException:
            print(f"⚠️ Contact with email '{email}' not found.")
            return False
        except ApiException as e:
            print(f"❌ Error updating contact status for '{email}': {e}")
            return False


# --- Singleton Instance ---
crm_service = CRMService()


# --- Main Execution ---
if __name__ == "__main__":
    if crm_service.client:
        print("Testing CRMService...")
        leads = crm_service.get_contacts(limit=5)
        
        if leads:
            print(f"\n✅ Found {len(leads)} contacts in CRM:")
            for lead in leads:
                print(f"  - {lead.full_name} | {lead.email}")
        else:
            print("\n⚠️ No contacts found or an error occurred.")
    else:
        print("Could not run tests as CRMService initialization failed.")
