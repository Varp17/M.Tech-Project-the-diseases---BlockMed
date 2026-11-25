# Cloud Computing Study Notes

Detailed answers and diagrams for Units 1 to 5

These notes explain the concepts, working, examples, advantages, and limitations of the topics in the supplied syllabus. Diagrams are simplified so that they are easy to reproduce in an examination. Sources for definitions and platform details appear at the end.

**Study map:** Unit 1 - fundamentals and virtualization; Unit 2 - cloud architecture and service models; Unit 3 - enterprise cloud services and capacity planning; Unit 4 - Aneka; Unit 5 - business applications and cloud platforms.

**Reading note:** The handwritten abbreviation in Unit 3 is interpreted as PRaaS, Process as a Service, based on the surrounding list of services.

# Unit 1 Cloud Computing and Virtualization

## 1.1 Cloud computing

Cloud computing is a model for providing computing resources such as servers, storage, networks, platforms, and software over a network when users need them. Resources are drawn from a shared pool, provisioned and released quickly, and monitored so usage can be measured. The user normally interacts with a web portal or API rather than purchasing and maintaining all of the underlying hardware. [1]

[[diagram:cloudflow]]

**Working:** (1) A user sends a request through a browser, application, command-line tool, or API. (2) The provider authenticates the request and checks permissions. (3) A management system selects and allocates suitable pooled resources. (4) The requested service runs on those resources. (5) Monitoring measures availability and use, and resources may be adjusted or released when no longer needed.

**Example:** An online retailer launches extra virtual servers during a sale and removes them afterwards. It can store product images in cloud storage and use a managed database for transactions. The retailer still designs its application and access controls, even though a provider operates the data centres.

**Benefits:** Rapid deployment, flexible capacity, access from different locations, reduced initial hardware expenditure, and access to managed services. **Limitations:** Dependence on connectivity, ongoing charges, provider dependencies, governance demands, possible service outages, and security responsibilities shared between customer and provider.

**Cloud versus traditional IT:** In a conventional owned data centre, an organization normally purchases capacity in advance. Cloud capacity can often be obtained as a service and adjusted as demand changes. Cloud is an operating and delivery model; virtualization is one enabling technology and is not itself the complete definition of cloud.

## 1.2 Essential characteristics of cloud computing

According to NIST, a cloud model has five essential characteristics. [1]

- **On-demand self-service:** A consumer can request computing capacity, such as a virtual server or storage, automatically without a human approval conversation with each provider.
- **Broad network access:** Services are available over a network through standard mechanisms and can be accessed by suitable clients, including laptops, phones, and workstations.
- **Resource pooling:** A provider pools resources for multiple customers. Resources are dynamically assigned according to demand, while controls isolate customers. Users usually do not control the exact physical location of the resources.
- **Rapid elasticity:** Capacity can be added and released rapidly, sometimes automatically. For example, additional web instances may be created during a peak and removed afterwards.
- **Measured service:** Usage is monitored and reported using appropriate metrics such as instance time, stored data, requests, or data transfer. Measured service supports transparency and usage-based charging; a particular contract may also include fixed charges.

**Scalability and elasticity:** Scalability is the ability of a system to handle growth by increasing resources. Elasticity is the ability to increase and decrease allocated resources as demand changes. A scalable system can be operated with a fixed allocation; an elastic system adjusts the allocation.

## 1.3 Basic cloud reference model

A reference model describes the major layers and their relationships without prescribing a single product. A simple conceptual stack begins with hardware, places resource abstraction and infrastructure above it, and provides platforms and applications to consumers. Security, monitoring, and management apply across the stack. The models can be composed, but an offering need not always be built on another provider's service offering. [2]

[[diagram:servicestack]]

- **Physical resources:** Data-centre buildings, power, servers, disks, and network equipment provide raw computing capacity.
- **Resource abstraction and control:** Virtualization, containers, software-defined networking, and management software allocate, isolate, and control physical resources.
- **Infrastructure services:** Virtual machines, storage, and networks are presented to users as configurable resources.
- **Platform services:** Managed runtimes, developer tools, middleware, and related services allow developers to deploy applications without operating every infrastructure component.
- **Application services:** Complete applications are accessed by end users through a browser, application, or API.

In an exam, label both the layers and their function. A more formal NIST reference architecture, including the actors and management functions, is explained in Unit 2.

## 1.4 Applications of cloud computing

- **Storage, backup, and disaster recovery:** Organizations retain files and backup copies remotely, and may recover services after failures. Recovery time and recovery-point requirements must be planned and tested.
- **Web and mobile applications:** Web servers and APIs can scale to changing traffic, while managed services supply databases and authentication.
- **Education and collaboration:** Learning-management systems, video meetings, and document sharing connect users in different locations.
- **Business operations:** Cloud CRM and ERP support sales, service, finance, purchasing, and inventory.
- **Big data and artificial intelligence:** Large datasets can be stored and analyzed using on-demand computing clusters and accelerators.
- **Scientific research and healthcare:** Researchers process genomic or geospatial datasets; healthcare organizations can support telemedicine and secure data exchange where appropriate controls are in place.
- **Software development and testing:** Teams create temporary test environments and automate builds without buying dedicated hardware for each project.

## 1.5 Virtualization and hypervisors

Virtualization creates a logical representation of a computing resource instead of exposing only the physical resource directly. A single physical machine can host several virtual machines (VMs), each with virtual CPU, memory, storage, and a guest operating system. The virtual machine monitor, or **hypervisor**, allocates hardware and helps isolate VMs.

[[diagram:hypervisor]]

**Type 1 or bare-metal hypervisor:** Runs directly on the host hardware, with guest VMs above it. It is widely used in data centres. Examples include VMware ESXi, Microsoft Hyper-V in its bare-metal role, and Xen-based systems.

**Type 2 or hosted hypervisor:** Runs as an application on a host operating system. It is convenient for desktop testing and development; VirtualBox is an example.

**How it works:** The hypervisor creates virtual hardware for each guest, maps virtual resources to physical resources, schedules CPU access, manages memory, and mediates access to storage and networking. Hardware support and the hypervisor's design determine the exact mechanisms and overhead.

**Virtual machines versus containers:** A VM includes a guest operating system on virtual hardware; a container usually isolates processes that share the host kernel. Containers are commonly lighter and start quickly, while VMs provide an operating-system boundary and can run different guest operating systems. Neither approach automatically makes a workload secure.

## 1.6 Taxonomy of virtualization

Virtualization can be classified by the resource or abstraction being virtualized; these categories can overlap in a real system.

[[diagram:taxonomy]]

- **Server or hardware virtualization:** A hypervisor divides a physical server into VMs. In full virtualization an unmodified guest sees virtual hardware; paravirtualization involves guest cooperation through interfaces; hardware-assisted virtualization uses processor features to support virtualization.
- **Operating-system-level virtualization:** Multiple isolated containers share one host kernel. They can package applications and dependencies but do not provide separate guest kernels in the usual model.
- **Storage virtualization:** Physical disks or storage systems are combined or abstracted into logical volumes or pools, making allocation and management more flexible.
- **Network virtualization:** Logical networks, virtual switches, routers, and firewalls are created independently of specific physical network devices.
- **Desktop virtualization:** A user's desktop environment runs in a data centre or cloud and is accessed remotely.
- **Application virtualization:** An application runs in an isolated package or environment without relying on a conventional installation on every client device.
- **Data virtualization:** A logical access layer presents data from several sources through a unified view; this does not necessarily copy all data into one database.

## 1.7 Characteristics, advantages, and disadvantages of virtualization

**Main characteristics**

- **Partitioning:** A host's CPU, memory, and storage can be divided among multiple VMs.
- **Isolation:** Problems in one VM are generally contained by its boundary, although vulnerabilities or resource contention can still affect others.
- **Encapsulation:** A VM's configuration and virtual disks can be represented as files or managed images, facilitating copying, snapshots, and deployment.
- **Hardware independence:** A VM can often run on different compatible hosts because it sees an abstract hardware interface. Compatibility and licensing still matter.
- **Resource sharing and dynamic allocation:** Physical resources are shared and can sometimes be resized or reassigned as needs change.

**Advantages:** Better utilization through server consolidation; rapid provisioning; separation of development and test environments; easier backup or migration in suitable configurations; support for multiple guest operating systems; and reduced physical hardware footprint.

**Disadvantages:** Some overhead and possible performance variation; host failure can affect multiple VMs; hypervisor vulnerabilities can have a wide impact; management and licensing add complexity; VM sprawl can waste resources; and excessive overcommitment can cause contention. Snapshots also do not replace an independently tested backup.

# Unit 2 Cloud Architecture and Service Models

## 2.1 Cloud reference architecture

The NIST reference architecture describes five main actors and the provider's internal organization. An actor is a role; a single organization can play more than one role. [2]

[[diagram:nist]]

- **Cloud consumer:** The person or organization that uses a cloud service and agrees to its terms.
- **Cloud provider:** The organization that makes cloud services available and operates the resources and management functions behind them.
- **Cloud broker:** An intermediary that can help select, combine, customize, or manage services from one or more providers.
- **Cloud carrier:** The network or transport intermediary that provides connectivity between consumer and provider.
- **Cloud auditor:** An independent assessor of aspects such as security, performance, or compliance.

Inside a provider, **service orchestration** coordinates the service layer, resource abstraction and control, and physical resources. **Cloud service management** includes business support, provisioning and configuration, portability, and interoperability. **Security and privacy** apply across these functions. A service-level agreement (SLA) states agreed service commitments and conditions; an SLA is not a substitute for architecture or backups.

## 2.2 Infrastructure as a Service IaaS

IaaS provides configurable infrastructure such as compute instances, networks, and storage. The provider manages the physical facilities and underlying infrastructure; the customer normally manages the guest operating system, installed software, applications, data, and relevant network or access settings.

**How it works:** A customer chooses an image, instance size, storage, network, and access settings. The provider provisions a virtual machine or other compute resource. The customer installs and operates the required software and can change the provisioned resources as needed.

**Example:** An organization launches Amazon EC2 instances to run its own application. It is responsible for configuring and patching the guest OS and application, while AWS operates the underlying infrastructure.

**Benefits:** High control, flexible configurations, support for existing software, and no need to buy servers upfront. **Limitations:** The customer has substantial administration and security duties, and costs can rise if resources are oversized or left running.

## 2.3 Platform as a Service PaaS

PaaS supplies a managed application platform such as a runtime and deployment environment. Developers build or deploy application code while the provider manages much of the infrastructure and platform. The customer remains responsible for its code, data, identities, application configuration, and the security duties defined by the service.

**Working:** A developer writes an application, defines configuration, deploys it to the platform, and connects needed services. The platform creates instances and may manage scaling, operating-system maintenance, and application hosting according to its specific capabilities.

**Examples:** Google App Engine and Azure App Service are managed application platforms; exact responsibilities and supported features differ by product.

**Benefits:** Faster development and deployment, less server administration, integrated developer services, and convenient scaling. **Limitations:** Runtime or configuration restrictions, provider-specific interfaces, migration effort, and less control of lower layers.

## 2.4 Software as a Service SaaS

SaaS provides a complete application operated by the provider and accessed by users through a browser, app, or API. The consumer generally controls user accounts, data, and available application settings rather than managing the underlying application runtime or servers.

**Examples:** A hosted email service, an online office suite, or a cloud CRM application. An organization subscribes, creates user accounts, configures permissions, and uses the application.

**Benefits:** Quick access, limited local installation, provider-managed updates, and access from many locations. **Limitations:** Less customization or infrastructure control, dependence on the provider, data migration concerns, and recurring subscription costs.

[[diagram:responsibility]]

**Comparison:** IaaS offers the most direct infrastructure control, PaaS focuses on deploying applications, and SaaS delivers finished software. In all three, responsibility depends on the product and agreement; customers still have duties such as managing their users, data, and configuration.

## 2.5 Cloud deployment models

A deployment model describes who can use a cloud and how it is organized; it is separate from the IaaS, PaaS, and SaaS service categories. [1]

[[diagram:deployment]]

- **Public cloud:** Infrastructure is available for use by the general public and operated by a provider. It offers broad access and flexible capacity, but customers must follow provider controls and service terms. Example: services offered publicly by AWS, Azure, or Google Cloud.
- **Private cloud:** Infrastructure is provisioned for exclusive use by a single organization. It may be managed by the organization or a third party, and it may be on or off premises. It can offer greater governance over a dedicated environment, but the organization or its operator still bears management costs.
- **Community cloud:** Infrastructure is shared exclusively by organizations with common concerns, such as a group of research institutions with shared security requirements. Governance and cost can be shared, but agreement among members adds complexity.
- **Hybrid cloud:** Two or more distinct cloud infrastructures remain separate but are connected by technology that enables data or application portability. Example: a private cloud handles baseline workloads and uses a public cloud for additional batch capacity, with appropriate networking and data controls.

**Exam point:** A server room is not automatically a private cloud; it also needs cloud characteristics such as self-service and resource pooling where applicable. A system using both local and public resources is not necessarily a hybrid cloud unless the relevant cloud environments are connected as described above.

## 2.6 Challenges in cloud computing

- **Security and privacy:** Misconfigurations, stolen credentials, and excessive permissions can expose data. Use least privilege, encryption, monitoring, and suitable incident response.
- **Availability and disaster recovery:** Providers and network links can fail. Design for the required availability, maintain backups, and test restoration and failover.
- **Vendor lock-in and portability:** Proprietary APIs and data formats can make migration expensive. Document dependencies and evaluate portable interfaces where useful.
- **Interoperability:** Applications and data must work across services, providers, and on-premises systems; interfaces, identity, and data formats may differ.
- **Performance and latency:** Network distance, bandwidth, variable load, and shared resources can affect response time. Measure the actual workload and place resources appropriately.
- **Cost management:** Idle resources, data transfer, storage growth, and managed-service usage can increase the bill. Set budgets, measure consumption, and remove unneeded resources.
- **Governance and compliance:** Data location, retention, auditing, contracts, and access must meet applicable organizational and legal requirements.
- **Scalability and fault tolerance:** A scalable component alone does not eliminate bottlenecks or single points of failure. Test capacity, handle retries carefully, and design for component failures.
- **Data management:** Moving, synchronizing, recovering, and deleting data at scale requires planning; replication does not automatically protect against accidental or malicious deletion.

# Unit 3 Enterprise Cloud Services and Capacity Planning

## 3.1 Storage as a Service STaaS

Storage as a Service provides remote storage capacity through a network as a managed service. Consumers store and retrieve data without purchasing and administering every physical disk themselves. Pricing can depend on stored volume, requests, data transfer, storage tier, and other factors.

[[diagram:xaas]]

**Working:** A user or application authenticates to a storage service, writes data through an API or supported protocol, and later retrieves it. The provider manages the physical storage infrastructure; the customer chooses appropriate permissions, retention, encryption, and backup arrangements for its data.

**Storage types:** Object storage stores data as objects with keys and metadata, often accessed using an API. Block storage provides volumes suitable for a server's filesystem or database. File storage provides shared files and directories through filesystem protocols. Amazon S3 is an example of object storage; its behavior should not be confused with a mounted block disk. [5]

**Advantages:** Flexible capacity, remote access, reduced hardware management, and choices for backup or archival. **Limitations:** Network dependence, retrieval and transfer costs, access-control risks, and possible migration challenges. Durability, availability, redundancy, and retention depend on the chosen service and configuration.

## 3.2 Database as a Service DBaaS

DBaaS offers a database that the provider operates as a managed service. Depending on the offering, the provider may handle provisioning, software maintenance, backups, replication, or scaling. The customer still designs the schema, manages data and access, tunes queries, and configures options within the agreed responsibility model.

**Working:** (1) Select a database engine and service configuration. (2) Create the database and its access rules. (3) Connect applications using a supported driver or API. (4) Store and query data. (5) Monitor performance, costs, backup, and recovery.

**Examples:** A managed relational database stores e-commerce orders using SQL and transactions; a managed NoSQL database may support a different data model and access pattern.

**Benefits:** Faster setup, reduced routine administration, managed backup options, and convenient capacity changes. **Limitations:** Costs can increase with workload; supported database extensions and configuration may be restricted; migration and query optimization remain important. Managed backups should be checked and restoration should be tested.

## 3.3 Process as a Service PRaaS

Process as a Service delivers or orchestrates a business process using cloud-based services. The focus is the end-to-end workflow: the people, rules, applications, approvals, and data exchanges needed to complete a business outcome. It is sometimes discussed alongside Business Process as a Service (BPaaS), although naming varies across vendors and textbooks.

**Example order-to-cash process:** A customer submits an order; the workflow checks stock, requests payment authorization, creates an invoice, schedules delivery, and notifies the customer. Different steps can use different software services, while a process engine tracks state and exceptions.

**Components:** A workflow definition, event or request trigger, business rules, application connectors, task assignments, monitoring, and exception handling. A process may include both automated steps and human approvals.

**Advantages:** Standardized execution, quicker rollout, visibility of process status, and use of services across organizational boundaries. **Limitations:** Integration complexity, exposure of business data across systems, process customization constraints, and the need to handle failed or repeated steps safely.

## 3.4 Information as a Service

Information as a Service makes data or derived information available through a service interface. A consumer requests information without needing to know every detail of the underlying storage or the source system. The provider can collect, clean, transform, combine, or publish information.

**Example:** A weather-data API accepts a location and returns a forecast; a financial-information service returns authorized market data. In an enterprise, a service might provide a current customer profile assembled from multiple systems.

**Working:** Data sources feed an information layer; that layer validates and transforms the data, applies permissions, and publishes results through an API or other interface. Consumers must account for source quality, update frequency, data definitions, privacy, and service availability.

**Advantages:** Reuse of information, consistent interfaces, and easier access across applications. **Limitations:** Stale or inaccurate source data, privacy obligations, dependence on the provider, and differences in meaning between source systems.

## 3.5 Integration as a Service

Integration as a Service, commonly called integration Platform as a Service (iPaaS) in modern products, connects applications and data sources through managed integration tools. It may connect cloud applications with one another and with on-premises systems.

**Example:** When a sales application records an order, an integration service transforms the order format, sends the result to ERP, and returns the shipment status to the sales application.

**Typical functions:** Connectors and APIs, message routing, transformation between formats, workflow or event handling, monitoring, retry logic, and authentication. Some integrations are synchronous request-response calls; others use asynchronous messages or scheduled batches.

**Benefits:** Reusable connectors, reduced point-to-point integration, and centralized visibility. **Challenges:** Data consistency, API limits, latency, identity and secret management, cost, and handling duplicate or failed messages. Design retries and idempotency so a repeated message does not accidentally create a duplicate order.

## 3.6 Testing as a Service TaaS

Testing as a Service provides test infrastructure, tools, or testing activities as a service. Teams can use temporary environments and automated services for functional, performance, compatibility, or security testing, subject to the provider's rules and the test owner's authorization.

**Working:** Define requirements and a test plan; create a test environment and appropriate test data; run tests; collect logs and results; fix defects; and repeat. Automated pipelines can create and remove test resources for each release.

**Example:** Before a sale, a retailer generates controlled test traffic to check whether its web application meets a response-time target. It then examines the database and application bottlenecks and repeats the test after changes.

**Benefits:** On-demand test capacity, access to specialized tools, parallel testing, and reduced setup time. **Limitations:** Test environments may differ from production; sensitive test data needs protection; external traffic generation requires authorization; and results are only as useful as the test design.

## 3.7 Capacity planning and cloud scale

Capacity planning estimates the resources needed to meet a workload's performance, availability, and cost targets. The aim is to avoid both overprovisioning, which wastes money, and underprovisioning, which causes slow responses, errors, or missed service targets.

[[diagram:capacity]]

**Steps:**

1. **Describe the workload:** Identify request volume, peak periods, growth, data size, and service-level objectives such as response time and availability.
2. **Measure a baseline:** Record CPU, memory, network, disk I/O, database connections, throughput, error rate, and latency under representative load.
3. **Find bottlenecks:** Use load tests to find which component limits end-to-end performance. A database or third-party API may limit a system even when web servers are idle.
4. **Forecast and size:** Estimate future average and peak demand, include a safety margin, and account for failures, resource quotas, startup time, and regional limits.
5. **Choose a scaling strategy:** Scale vertically by increasing one instance's capacity, or horizontally by adding instances. Use load balancing, caching, queues, or database scaling as appropriate.
6. **Monitor and revise:** Define scaling thresholds and budgets; test scale-out and scale-in; review performance and costs regularly.

**Worked example:** A tested web instance safely handles 80 requests per second at the target latency. For a forecast peak of 600 requests per second and 25% headroom, planned demand is 600 x 1.25 = 750 requests per second. Required instances = ceiling(750 / 80) = 10. This assumes linear scaling and that the database, network, and other components can support the load. If the system must sustain a one-instance failure, provision at least 11 instances and verify it through testing.

**Elasticity is not infinite capacity:** Account for instance startup delay, service quotas, traffic spikes, dependency bottlenecks, and costs. Good planning combines automatic scaling with realistic limits, observability, and tested failure recovery.

# Unit 4 Aneka Cloud Platform

## 4.1 Introduction to Aneka

Aneka is a cloud application development and execution platform from Manjrasoft. It provides a software framework for developing distributed applications and a runtime for executing them over a collection of physical or virtual machines. A machine participating in an Aneka cloud hosts an Aneka Container configured with appropriate services. [3]

The platform is commonly described using the **Platform Abstraction Layer (PAL)** and three groups of container services: **fabric**, **foundation**, and **application or execution services**. Security and persistence are cross-cutting concerns. Applications can use programming models such as Task, Thread, and MapReduce, depending on the platform version and configuration. [3][4]

**Typical use:** A researcher splits independent simulation cases into tasks. An Aneka client submits the tasks; scheduling services allocate them to worker nodes; workers execute them and send results back. Aneka can use suitable local and cloud resources when configured for them.

**Advantages:** Multiple distributed programming models, service-based extensibility, scheduling support, and the possibility of combining resources. **Limitations:** Deployment and integration require configuration; application performance still depends on task independence, communication, and available capacity. Product capabilities and supported environments vary by version.

## 4.2 Aneka architecture

[[diagram:aneka]]

**Physical and virtual resources:** The lowest layer consists of networked machines or virtual machines with their operating systems. These machines provide CPU, memory, storage, and communication capacity.

**Platform Abstraction Layer:** PAL abstracts platform-specific details and presents a more uniform interface to upper services. It assists portability across supported execution environments and exposes relevant machine and system information. PAL is a software abstraction, not a separate cloud deployment model.

**Fabric services:** These interact closely with the underlying resources and help manage the cloud's physical or virtual infrastructure. Examples include hardware profiling, monitoring, and dynamic provisioning of additional nodes where supported and configured.

**Foundation services:** These provide common infrastructure for the distributed system, independent of one particular application programming model. Examples include membership and resource discovery, storage or file support, accounting, billing, and resource reservation where available.

**Application or execution services:** These implement the scheduling and execution of applications expressed in a supported programming model. Model-specific scheduler and executor services coordinate work and perform it on worker nodes.

**Cross-cutting functions:** Security and persistence support the container and its services across layers. Security addresses authentication and authorization; persistence retains relevant state according to the configured implementation. The exact service set varies by deployment and version.

## 4.3 Aneka Container

The Aneka Container is the configurable runtime hosted on each participating node. It is a service container, not the same thing as an operating-system container such as a Docker container. Its installed services determine a node's responsibilities.

[[diagram:anekaflow]]

**Master or coordinator role:** A node configured with scheduling and management services receives application work, selects suitable resources, dispatches work, and tracks completion. A particular deployment may distribute management functions across nodes.

**Worker role:** A node configured with execution services receives assigned tasks, runs them, and returns status and results. A node can have more than one role depending on its configured services.

**Execution sequence:** The client creates an application using an Aneka programming model; the client submits work to the configured service; the scheduler dispatches work to workers; workers execute and report results; the client collects results. Monitoring and fault handling assist operation, but actual guarantees depend on the model and configuration.

## 4.4 PAL fabric foundation and application services

**PAL:** Provides an interface between upper services and platform-specific functions. Its purpose is to reduce direct dependencies on underlying host details; for example, a service can obtain machine information through an abstraction.

**Fabric services:** Concern actual resources: discover or profile the machine, monitor conditions, and acquire or release additional nodes when dynamic provisioning is available. They answer questions such as 'What resources exist and what is their status?'

**Foundation services:** Supply shared logical management and support: membership, discovery, storage, accounting, and similar cross-application capabilities. They answer questions such as 'Which nodes belong to this cloud, and how is usage recorded?'

**Application services:** Implement programming-model-specific scheduling and execution. They answer questions such as 'Which worker should run this task, and how is the result returned?'

**Relationship:** PAL makes the host accessible through a common abstraction; fabric manages underlying capacity; foundation supplies shared distributed-system services; application services execute user workloads. Security and persistence support these layers across the container.

## 4.5 Types of Aneka deployment

[[diagram:anekadeploy]]

- **Private Aneka cloud:** Containers run on resources dedicated to one organization, such as its servers or workstations. The organization can govern local access and capacity but must plan and operate the environment.
- **Public-cloud-based Aneka deployment:** Aneka Containers run on rented public-cloud instances. Compute capacity can be provisioned as needed, subject to provider compatibility, access controls, quotas, and cost.
- **Hybrid Aneka cloud:** A private Aneka installation and external cloud resources work together. For example, local worker nodes handle usual demand and additional cloud workers are provisioned for a batch peak. Network reachability, security, compatible images, data transfer, and cost must be planned.

The deployment model describes the placement and ownership of resources; the container architecture and programming model explain how the distributed application runs on them.

## 4.6 Aneka SDK and programming models

The Aneka software development kit (SDK) supplies libraries, APIs, programming abstractions, and supporting tools for building applications that submit distributed work to an Aneka cloud. The exact APIs and supported languages vary by release. [3][4]

- **Task model:** Express an application as a collection of individual tasks, often suitable for independent or loosely coupled jobs. Example: render many independent animation frames.
- **Thread model:** Provides an abstraction resembling threaded programming for suitable distributed work. Developers must still consider network communication, synchronization, and data movement.
- **MapReduce model:** A map phase transforms input records into intermediate key-value results; a grouping or shuffle stage groups values by key; a reduce phase combines each key's values. Example: count words across many documents.

**General development workflow:** Identify a workload that can be partitioned; select a programming model; implement the work units and result handling; configure the Aneka client and cloud endpoints; submit the application; monitor execution; gather and validate the results. Performance depends on computation size, communication cost, task granularity, and available resources.

**MapReduce example:** Map each word to (word, 1); group pairs with the same word; reduce each group by adding its values. If the input contains 'cloud cloud storage', the output is cloud = 2 and storage = 1.

# Unit 5 Business Applications and Cloud Platforms

## 5.1 Customer Relationship Management CRM

CRM is a business strategy supported by software for managing interactions with existing and potential customers. A CRM system brings together customer information and activities so marketing, sales, and support teams can coordinate their work.

[[diagram:crm]]

**Main functions:**

- **Marketing:** Segment audiences, manage campaigns, capture leads, and measure campaign responses.
- **Sales:** Track leads, opportunities, quotations, contacts, and progress through a sales pipeline.
- **Customer service:** Record support requests, assign cases, track resolutions, and maintain a history of interactions.
- **Analytics:** Use reports and dashboards to study sales trends, service response, and customer retention.

**Working example:** A customer completes a web inquiry. CRM records a lead; a sales representative follows up and converts it into an opportunity; after a sale, support staff can view the interaction history and respond to a service request. Proper permissions limit which staff can access the customer's information.

**Cloud CRM:** A provider hosts the application and makes it available through the network, usually as SaaS. Benefits include faster adoption, access across locations, and provider-managed updates. Challenges include subscription costs, data quality, integration with ERP, privacy, provider dependency, and training. Salesforce Sales Cloud is an example of a cloud CRM product.

## 5.2 Enterprise Resource Planning ERP

ERP integrates core internal business processes and data across an organization. Typical modules include finance and accounting, procurement, inventory, production, human resources, and supply-chain operations. The goal is to coordinate activities through shared information and consistent business rules.

[[diagram:erp]]

**Working example:** A sales order enters ERP. The inventory module checks available stock, procurement may initiate a purchase if stock is insufficient, the warehouse records dispatch, and the finance module creates an invoice and updates the accounts. The exact flow depends on organizational configuration.

**Advantages:** Reduced duplicate data entry, visibility across departments, better process coordination, consistent reporting, and potentially faster transaction processing. **Limitations:** Implementation and migration can be costly; process changes and training require effort; poor master data affects every module; and integration or customization can be complex.

**Cloud ERP:** A provider hosts some or all ERP capabilities. Depending on the offering, the customer configures business processes and manages its users and data while the provider operates the service. Connectivity, contract terms, backup, access controls, and data migration should be evaluated.

**CRM versus ERP:** CRM concentrates on customer-facing relationships such as marketing, sales, and service. ERP concentrates on integrated enterprise operations such as finance, inventory, and procurement. They overlap around orders and customer data and are often connected rather than treated as mutually exclusive systems.

## 5.3 Amazon EC2 and Amazon S3

**Amazon Elastic Compute Cloud (EC2)** provides resizable compute capacity, commonly as virtual machine instances. An instance is launched from an Amazon Machine Image (AMI), which supplies an initial software configuration. The user selects an instance type, network, security settings, and storage appropriate to the workload. [5][6]

[[diagram:ec2s3]]

**Important EC2 components:**

- **AMI:** A template used to launch an instance, including an operating-system image and other configured software.
- **Instance type:** Determines the combination of compute, memory, networking, and other capabilities.
- **VPC and subnet:** Provide the virtual network and subnet in which the instance is placed.
- **Security group:** Controls permitted inbound and outbound network traffic for associated resources.
- **Storage:** Amazon EBS provides block volumes commonly attached to EC2; instance-store storage is temporary and has a different lifecycle. Storage persistence and deletion depend on the selected configuration.
- **Identity and access:** IAM permissions and roles control access to AWS resources; a key pair or another supported mechanism can be used for operating-system access.

**Typical EC2 workflow:** Choose an AMI and instance type; configure networking, access, and storage; launch the instance; install and run the application; monitor it; and stop or terminate it when no longer needed, accounting for any remaining storage and other charges.

**Amazon Simple Storage Service (S3)** is primarily an object storage service. In the common general-purpose bucket model, an object contains data and metadata and is identified by its key within a bucket. A bucket is created in an AWS Region. Applications use supported APIs to put, get, or manage objects. [5]

**S3 capabilities:** Access can be governed through IAM and bucket policies; versioning can retain multiple object versions; lifecycle rules can transition or expire objects; and storage classes serve different access patterns. Configure access, encryption, retention, and backup or replication according to the application. Versioning helps with recovery but does not replace a complete backup strategy.

**EC2 versus S3:** EC2 runs computation and application code; S3 stores and retrieves objects. They are complementary: an application on EC2 can read an image from an S3 bucket, process it, and write the result back using an appropriate IAM role. S3 is not itself an EC2 virtual machine or a conventional block volume.

## 5.4 Google App Engine architecture

Google App Engine is a managed platform for building and hosting applications. Developers deploy an application, while App Engine manages much of the underlying hosting and can scale instances according to the selected environment and configuration. [7][8]

[[diagram:gae]]

**Application hierarchy:** A Google Cloud project contains an App Engine application. The application contains one or more **services**; each service has one or more deployed **versions**; versions run in one or more **instances**, as needed and configured. Traffic can be directed or split between versions for testing, rollout, or rollback.

**Request flow:** A user sends a web request. App Engine routing directs it to a service and version, and an instance executes the application code. The code can call other Google Cloud services, such as managed databases or Cloud Storage, subject to configuration and permissions. Logs and monitoring help operators observe behavior.

**Standard environment:** Applications use supported runtimes in a managed sandbox. It is suited to rapid scaling and can scale to zero when the selected settings allow it.

**Flexible environment:** Applications run in containers on Compute Engine VMs and support more runtime customization. Scaling characteristics and minimum-instance behavior differ from the standard environment. Consult the current documentation for supported languages, limits, and configuration. [8]

**Advantages:** Reduced server administration, managed deployment, versioning, traffic management, and scaling. **Limitations:** Environment constraints, provider-specific configuration, cost considerations, and dependency on supported runtimes and services. The customer remains responsible for application logic, data, permissions, and secure configuration.

## 5.5 Core concepts of Microsoft Azure

Microsoft Azure is a cloud platform offering compute, storage, networking, databases, analytics, security, and application-hosting services. Its resource organization and geographic architecture help customers manage access, costs, and availability. [9]

[[diagram:azure]]

**Management hierarchy:** Management groups can organize multiple subscriptions; a **subscription** provides a management, billing, and access scope; a **resource group** is a logical container for related resources; and a **resource** is a manageable service instance, such as a VM, storage account, or virtual network. A resource group is a management boundary, not a physical location enclosing all of its resources.

**Geography and resilience:** A **region** is a geographic area containing Azure data-centre infrastructure. Some regions have **availability zones**, which are physically separated groups of data centres within the region. Service and zone support vary by region. Choosing multiple zones or regions can help resilience when the application and its data are designed and tested for failover.

**Core service categories:** Azure Virtual Machines supply infrastructure compute; Azure App Service hosts web applications; Azure Blob Storage stores object data; Azure Virtual Network provides private networking; and Azure SQL Database is a managed relational database service. Microsoft Entra ID supports identity, while Azure role-based access control assigns permissions at appropriate scopes.

**Azure Resource Manager (ARM):** ARM is Azure's deployment and management service. It provides a consistent management layer for creating, updating, and deleting resources and supports declarative templates and access control. [9]

**Example:** A team creates a subscription and resource group, deploys a web app and database, configures identity and networking, places resources in a suitable region, and monitors usage and performance. The team must still protect credentials and data and configure the services correctly.

## 5.6 Cloud applications in healthcare

[[diagram:health]]

**Use cases:** Securely accessible electronic health records, teleconsultation, medical imaging storage and analysis, appointment systems, remote patient monitoring, and research analytics. Different use cases have different clinical, privacy, and legal requirements.

**Illustrative workflow:** A clinic captures a patient's information or imaging data; authorized systems send it through a protected connection to cloud-hosted storage or applications; an authorized clinician retrieves and reviews it; the system records access and provides controlled sharing when appropriate.

**Benefits:** Collaboration between authorized clinicians, scalable image storage, access to remote-care systems, and use of computing resources for analysis. **Challenges:** Patient consent and confidentiality, access control, audit trails, service availability, data residency, secure integration with hospital systems, and validation of clinical software. Healthcare decisions and deployments must comply with the rules applicable to their location and organization.

## 5.7 Cloud applications in geoscience

[[diagram:geo]]

Geoscience uses spatial and temporal data from satellites, sensors, field surveys, weather models, and geological studies. Cloud systems can store large datasets and execute parallel processing or simulations near those datasets.

**Illustrative workflow:** Satellite imagery and sensor measurements are ingested; data is cleaned, registered, and stored; parallel jobs process tiles or simulate a physical system; results are combined into maps or models; researchers visualize and interpret the output.

**Examples:** Land-use mapping, flood-risk modelling, seismic-data processing, climate analysis, and disaster monitoring. **Benefits:** Access to scalable compute and storage, collaboration, and the ability to process large datasets without owning a permanent cluster. **Challenges:** Large data-transfer costs, geospatial formats and coordinate systems, reproducibility, storage lifecycle, and the need to validate models and data quality.

## 5.8 Cloud applications in biology

[[diagram:biology]]

Biology and bioinformatics generate large datasets such as DNA sequence reads, protein information, and microscopy images. Cloud platforms support storage, reproducible pipelines, shared datasets, and large parallel analyses.

**Illustrative genomic workflow:** Collect and sequence a sample; upload authorized sequence data; perform quality control; align or otherwise analyze reads; identify candidate variants; annotate and interpret results; store outputs and provenance. The precise workflow depends on the biological question and data.

**Examples:** Genome analysis, protein research, population studies, drug-discovery pipelines, and large-scale microscopy. **Benefits:** On-demand compute, collaboration, and repeatable analysis environments. **Challenges:** Sensitive genomic data, access and consent requirements, transfer times, bioinformatics tool compatibility, cost control, and scientific validation. A computational finding requires appropriate domain interpretation and does not by itself establish a clinical diagnosis.

# References

[1] NIST, The NIST Definition of Cloud Computing, SP 800-145. https://csrc.nist.gov/pubs/sp/800/145/final

[2] NIST, NIST Cloud Computing Reference Architecture, SP 500-292. https://www.nist.gov/publications/nist-cloud-computing-reference-architecture

[3] Manjrasoft, Aneka architecture and platform brochure. https://www.manjrasoft.com/flyers/Brochure%20-%20Aneka.pdf

[4] Manjrasoft, Parallel Programming with Aneka Threads, chapter on programming models. https://www.manjrasoft.com/ParallelProgrammingWithAnekaThreads-Chapter.pdf

[5] Amazon Web Services, What is Amazon S3? https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html

[6] Amazon Web Services, Launch an Amazon EC2 instance. https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/tutorial-launch-a-test-ec2-instance.html

[7] Google Cloud, An overview of App Engine. https://docs.cloud.google.com/appengine/docs/an-overview-of-app-engine

[8] Google Cloud, Choose an App Engine environment. https://docs.cloud.google.com/appengine/docs/the-appengine-environments

[9] Microsoft Learn, What is Azure Resource Manager? https://learn.microsoft.com/azure/azure-resource-manager/management/overview
