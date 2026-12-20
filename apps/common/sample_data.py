"""Invented businesses and people for demonstrations. None of them exist.

Emails end in .example (reserved, never delivered). Phone numbers use +92 399, a prefix that is
not given to any network, so nobody real can be called by mistake.
"""

BUSINESSES = [
    {
        "photo": "clinic",
        "fields": {
            "name": "Gulmohar Family Clinic",
            "category": "clinics",
            "specialty": "Family medicine & children",
            "description": "A neighbourhood clinic for the whole family. Our doctors see adults "
            "and children for check-ups, fever and flu, vaccinations and long-term conditions "
            "such as diabetes and blood pressure. Lab samples are taken on site.",
            "phone": "+92 399 2140110",
            "email": "reception@gulmoharclinic.example",
            "neighborhood": "Clifton",
            "city": "Karachi",
            "address": "Ground Floor, Plot 14-C, Block 5, Clifton",
            "token_prefix": "GC",
        },
        "hours": ("09:00", "21:00"),
        "closed": [],
        "settings": {},
        "owner": ("Dr. Farah Siddiqui", "owner@gulmoharclinic.example"),
        "reception": ("Hina Aslam", "reception@gulmoharclinic.example"),
        "services": [
            ("General consultation", "Primary Care", 20, 2000, "See a doctor for any concern."),
            ("Child check-up", "Pediatrics", 20, 2500, "Growth, nutrition and general health."),
            ("Vaccination visit", "Preventive", 15, 1500, "Vaccine cost is charged separately."),
            ("Blood test & sample", "Diagnostics", 15, 1800, "Results by the next working day."),
            ("Diabetes & BP review", "Primary Care", 30, 3000, "Bring your recent reports."),
        ],
        "staff": [
            ("Dr. Farah Siddiqui", "Family physician", ("09:00", "15:00"), [0, 2, 4]),
            ("Dr. Usman Qureshi", "Child specialist", ("12:00", "20:00"), [0, 1, 2]),
            ("Sadia Anwar", "Senior nurse", ("09:00", "18:00"), [2, 3]),
        ],
    },
    {
        "photo": "dental",
        "fields": {
            "name": "Meenar Dental Studio",
            "category": "clinics",
            "specialty": "Dental care & smile design",
            "description": "Gentle, unhurried dentistry in the heart of Gulberg: cleaning, "
            "fillings, root canals and whitening. We explain every step and its cost first.",
            "phone": "+92 399 2240220",
            "email": "hello@meenardental.example",
            "neighborhood": "Gulberg",
            "city": "Lahore",
            "address": "2nd Floor, 48-B Main Boulevard, Gulberg III",
            "token_prefix": "MD",
        },
        "hours": ("10:00", "20:00"),
        "closed": [4],
        "settings": {"auto_confirm": False, "cancel_window_hours": 4},
        "owner": ("Dr. Bilal Rana", "owner@meenardental.example"),
        "reception": ("Maryam Javed", "reception@meenardental.example"),
        "services": [
            ("Dental check-up", "Preventive", 20, 2500, "Includes advice on daily care."),
            ("Scaling & polishing", "Preventive", 40, 7000, "Removes plaque and stains."),
            ("Tooth filling", "Restorative", 40, 8500, "Tooth-coloured filling, per tooth."),
            ("Root canal session", "Restorative", 60, 22000, "One of two or three sessions."),
            ("Teeth whitening", "Cosmetic", 60, 28000, "In-chair whitening in one visit."),
        ],
        "staff": [
            ("Dr. Bilal Rana", "Dental surgeon", ("10:00", "18:00"), [0, 2, 3]),
            ("Dr. Ayesha Malik", "Cosmetic dentist", ("12:00", "20:00"), [0, 1, 4]),
        ],
    },
    {
        "photo": "salon",
        "fields": {
            "name": "Zaibaish Hair & Beauty",
            "category": "salons",
            "specialty": "Hair, colour & bridal",
            "description": "A women's salon for cuts, colour, treatments and bridal looks. Book a "
            "stylist you like, or walk in and follow your token while you have a coffee nearby.",
            "phone": "+92 399 2340330",
            "email": "hello@zaibaish.example",
            "neighborhood": "F-7 Markaz",
            "city": "Islamabad",
            "address": "Shop 6, Jinnah Super Market, F-7 Markaz",
            "token_prefix": "ZB",
        },
        "hours": ("11:00", "21:00"),
        "closed": [],
        "settings": {"approaching_tokens": 1},
        "owner": ("Zainab Tariq", "owner@zaibaish.example"),
        "reception": ("Komal Riaz", "reception@zaibaish.example"),
        "services": [
            ("Haircut & blow-dry", "Hair", 45, 3500, "Wash, cut and styling."),
            ("Root touch-up", "Color", 60, 6500, "Colour for new growth only."),
            ("Balayage", "Color", 120, 24000, "Hand-painted highlights with toner."),
            ("Keratin treatment", "Hair", 120, 18000, "Smooths hair for up to four months."),
            ("Party styling", "Package", 60, 8000, "Hair styling and light make-up."),
        ],
        "staff": [
            ("Zainab Tariq", "Creative director", ("12:00", "20:00"), [0, 2, 4]),
            ("Nimra Shah", "Colour specialist", ("11:00", "19:00"), [0, 1, 2]),
            ("Areeba Khan", "Hair stylist", ("11:00", "21:00"), [0, 3, 4]),
        ],
    },
    {
        "photo": "barber",
        "fields": {
            "name": "Ustra House Barbers",
            "category": "salons",
            "specialty": "Cuts, beards & hot-towel shaves",
            "description": "A classic barber shop without the long bench. Take a token, see how "
            "many people are ahead of you, and come back when it is your turn.",
            "phone": "+92 399 2440440",
            "email": "hello@ustrahouse.example",
            "neighborhood": "DHA Phase 6",
            "city": "Karachi",
            "address": "Shop 3, 21st Commercial Street, DHA Phase 6",
            "token_prefix": "UH",
        },
        "hours": ("11:00", "22:00"),
        "closed": [0],
        "settings": {"auto_skip_minutes": 5, "cancel_window_hours": 1},
        "owner": ("Hamza Baig", "owner@ustrahouse.example"),
        "reception": ("Danish Iqbal", "reception@ustrahouse.example"),
        "services": [
            ("Classic haircut", "Hair", 30, 1200, "Scissor or machine cut with a wash."),
            ("Beard trim & shape", "Shave", 15, 700, "Finished with beard oil."),
            ("Hot-towel shave", "Shave", 30, 1000, "Traditional shave with a fresh blade."),
            ("Haircut + beard", "Package", 45, 1700, "Our most booked package."),
            ("Kids' haircut", "Hair", 20, 900, "For children under 10."),
        ],
        "staff": [
            ("Hamza Baig", "Master barber", ("12:00", "21:00"), [0, 1, 2, 3]),
            ("Shahzaib Ali", "Barber", ("11:00", "20:00"), [0, 1, 3, 4]),
            ("Kashif Mehmood", "Barber", ("13:00", "22:00"), [0, 1, 2, 3]),
        ],
    },
]

# Customers with an account. The first one is the sign-in to show the customer side.
CUSTOMERS = [
    ("Ali Hassan", "ali.hassan@mail.example"),
    ("Sana Yousuf", "sana.yousuf@mail.example"),
    ("Fahad Mirza", "fahad.mirza@mail.example"),
    ("Iqra Nadeem", "iqra.nadeem@mail.example"),
    ("Omar Farooq", "omar.farooq@mail.example"),
    ("Mahnoor Zafar", "mahnoor.zafar@mail.example"),
    ("Saad Rehman", "saad.rehman@mail.example"),
    ("Laiba Hameed", "laiba.hameed@mail.example"),
    ("Taimoor Akhtar", "taimoor.akhtar@mail.example"),
    ("Rabia Saleem", "rabia.saleem@mail.example"),
]

FIRST_NAMES = """
    Ahmed Asma Adeel Amna Babar Bushra Daniyal Erum Faisal Fatima Haris Hafsa Imran Javeria
    Junaid Kiran Kamran Lubna Moiz Mehwish Nabeel Noreen Owais Rida Rizwan Saima Salman Sidra
    Talha Tooba Umair Uzma Waqas Yusra Zeeshan Zoya
""".split()  # noqa: SIM905
LAST_NAMES = """
    Abbasi Akram Ansari Butt Chaudhry Dar Ghani Hashmi Hussain Jamil Kazmi Khalid Latif Memon
    Mughal Naqvi Niazi Paracha Raza Sheikh Sohail Tanveer Wahid Zaidi
""".split()  # noqa: SIM905

VISIT_NOTES = [
    "First visit.",
    "Please keep it short, I have a meeting afterwards.",
    "Coming with my mother, she needs a chair near the door.",
    "Same as last time, please.",
    "I may be five minutes late because of traffic.",
]
CUSTOMER_NOTES = [
    "Prefers evening appointments.",
    "Likes to be called by phone, not by message.",
    "Regular customer since the opening.",
]
CANCEL_REASONS = ["Travelling that day", "Feeling better now", "Work meeting", "Found another time"]
