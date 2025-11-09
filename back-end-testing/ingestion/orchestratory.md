

# Data Sourcing
Take the user inputs which pertain to data such as the following.

We can use [SpiderCrawl](https://spider.cloud) || [scrapfly](https://scrapfly.io)
We can also use slow method using curl cffi

### 1. Root website
ex: https://www.sjsu.edu/cmpe/faculty/

### 2. Search depth (1-x or unlimited)
ex: 2 , will only go to https://www.sjsu.edu/cmpe/faculty/{}/{}

### 3. Downloadable Data Sources
ex: Yes/True, will download pdfs, docx, txt's linked in site

Returns a list of docs with metadata and content? or reference to db collection? Not sure yet. Data and stats are sent to the front end for the user to confirm or edit this list. 

# Data Ingestion
Data is turned into embeddings and the resulting vectors are stored into chromadb.

If the user chose to download data sources, we must also have those stored somewhere so we can reference it for the user to download.

# Query Processing

The program which handles the queries is the same for all customers/users.

The only difference is which model they use and which chromadb they query.
