Fill in a declaration
---------------------

A **declaration** (also called a security objectives statement) is your answer to the evaluation framework
set up by your regulator. The framework is a list of **security objectives**. Each objective comes with
**security measures** grouped by **maturity level**, from the lowest level, where nothing is in place,
to the highest. For each objective, you declare which measures are implemented, justify them,
and describe the measures you plan to take.

Each declaration goes through the same cycle:

1. You fill in the declaration and submit it.
2. The regulator reviews each objective, and either accepts the declaration (**Passed**) or asks for changes (**Revision required**).
3. If changes are needed, you update the declaration and submit the new version, which the regulator reviews again.

This chapter describes your side of that cycle. The dashboard and its statuses are described in :doc:`dashboard`,
and the regulator's review in :doc:`review-a-declaration`.

.. important::

   Each regulator sets up its own frameworks. The objectives, the maturity levels, the names of the columns,
   which columns are shown, whether the justification and the planned measures are mandatory, and whether the
   score is shown, all depend on the framework of the declaration.
   The screenshots in this chapter are examples: your declarations can look different.

Create a declaration
~~~~~~~~~~~~~~~~~~~~

Click **New assessment** on the :doc:`dashboard`. In the **Create a new security objectives statement** pop-up,
select the **Evaluation Framework** and the **Year**, then click **Create**.
The new declaration opens straight away, with the status **Unsubmitted**.

To come back to it later, click its **Edit** icon (pencil) in the **Actions** column of the dashboard.

.. tip::

   To start from the answers of an existing declaration instead, use **Duplicate** on the dashboard.

.. _declaration-screen:

The declaration screen
~~~~~~~~~~~~~~~~~~~~~~

The declaration shows one security objective at a time. It opens on the first objective not fully filled in yet.
Its parts are numbered in the screenshot below and described one by one.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-01.png
   :alt: Declaration screen with its parts numbered
   :target: ../_static/images/security-objectives/fill-in-a-declaration-01.png

1. **Submission date** and **Last update**: The submission date stays empty until the declaration is submitted. On the dashboard, it remains the date of the first submitted version when the declaration is revised.

2. **Reference** and **Evaluation Framework**: The reference of the declaration, shared by all its versions,
   and the framework it answers.

3. **Review comment**: The speech bubble opens the regulator's comment on the whole declaration.
   It is greyed out until the regulator has sent the result of the review with a comment.

4. **Submit**: Sends the declaration to the regulator (see `Submit the declaration`_). It is shown only while the declaration is unsubmitted.

5. **Close**: Brings you back to the dashboard.

6. **Objective selector**: One button for each security objective of the framework, grouped by domain (D1, D2…)
   in the framework's order. Click a button to open that objective. The shape and colour of each button tell you how far
   the objective is filled in (see `Follow your progress`_).

   When the selector is too narrow for every button, only the domain you are in shows its buttons, inside a dark
   border. The other domains show their code and one symbol for the whole domain:

   - a red square if at least one of its objectives requires a revision;
   - a green circle if all its objectives are fully filled;
   - an empty circle if none of its objectives is started;
   - an orange triangle otherwise.

   Point at a domain to see its name and how many of its objectives are in each state. Click it to open its first
   objective not fully filled. If the domain you are in still does not fit, its buttons are split into pages of the
   same size, with arrows on each side to turn the page. The numbers of the objectives on the page shown appear under
   the domain code, for example 9–18.

7. **Previous** and **next** arrows: Move to the previous or the next objective, from one domain to the next.

8. **Table of contents**: Opens a panel with the number of objectives in each state for the whole declaration,
   and every domain with its objectives and their state, and how many of them are fully filled. Click a domain
   to list its objectives, and an objective
   to open it. The table of contents is available on every screen size.

9. **Icon Guide**: Shows the legend of the selector and of the maturity levels. Click it again to hide it.

10. **Objective**: The domain of the objective and its place in that domain, then the code, name and description
    of the objective displayed.

11. **Score**: The score of the objective (see `Follow your progress`_).

.. important::

   There is no **Save** button: each answer is saved as soon as you change it. A switch is saved when you flip it,
   and a text field when you leave it, for example by clicking elsewhere. You can click **Close** at any time
   and continue later.

Fill in an objective
~~~~~~~~~~~~~~~~~~~~

Each objective is a table with one row per security measure, grouped by maturity level, and a **Planned Measures** field below it.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-02.png
   :alt: Security objective with its measures grouped by maturity level, two measures implemented with their justification, one not implemented with the reason why, and the Planned Measures field
   :target: ../_static/images/security-objectives/fill-in-a-declaration-02.png

The columns are:

- **Maturity level**: The level the measures of the row belong to.
- **Security Measure**: The measure to put in place.
- **Evidence**: The evidence the regulator expects to see for that measure. You cannot edit it.
- **Measure Implemented?**: A switch to turn on for each measure that is in place.
- **Justification**: How the measure is implemented, and where the evidence can be found, or why it is not implemented.
- **Review comment**: The regulator's comment on the measure. You cannot edit it. The column appears once
  the regulator has sent the result of the review, or in a new version when the regulator commented on the earlier one.
  It is hidden while the declaration is **Under review**.

To fill in an objective:

1. Turn on **Measure Implemented?** for each measure in place.

   The lowest maturity level usually describes the situation where nothing is in place. It excludes the others:
   while one of its measures is on, the measures of the other levels cannot be changed, and while a measure
   of a higher level is on, the lowest level cannot be changed. Its justification is optional.

2. Write a **Justification** for each measure you have turned on.

   When the framework makes the justification mandatory, the field of a measure turned on without one is outlined
   in red, with the placeholder **Justification required**. For a measure that is off, the justification is optional:
   you can use it to explain why the measure is not implemented.

3. Describe in **Planned Measures** the measures you have in place and plan to take, with a schedule of their stages.

   When the framework makes it mandatory, this field is required unless every measure above the lowest level is on.
   While it is required and empty, it is outlined in red.

Follow your progress
~~~~~~~~~~~~~~~~~~~~

The buttons of the objective selector change as you answer. Click **Icon Guide** to see their meaning
and, below it, the number and name of each maturity level of the framework.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-03.png
   :alt: Legend of the objective selector and of the maturity levels
   :target: ../_static/images/security-objectives/fill-in-a-declaration-03.png

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Button
     - Legend
     - Meaning
   * - Grey outlined circle
     - Not filled
     - No measure of the objective has been answered yet.
   * - Orange triangle
     - Partially filled
     - The objective is started but not complete: no measure is turned on, a measure turned on has no justification,
       or the planned measures are missing.
   * - Green circle
     - Fully filled
     - Everything the framework requires for the objective is filled in. On a submitted declaration, the legend reads
       **Review passed**: the regulator accepted the objective.
   * - Red square
     - Revision required
     - The regulator asked for changes to the objective (see `Update a declaration`_).

The **score** of an objective adds up, for each maturity level above the lowest, the share of that level's measures
that are turned on: a level counts 1 when all its measures are on, 0.5 when one of its two measures is on, and so on.
The number after the slash is the highest maturity level of the framework. Depending on the framework,
the score is shown with this maximum, on its own, or not at all.

The **Progress** column of the :doc:`dashboard` shows the share of the objectives that are fully filled.

.. note::

   The score is for your information: it does not decide whether you can submit the declaration.

Submit the declaration
~~~~~~~~~~~~~~~~~~~~~~

The **Submit** button becomes available once every objective is fully filled, and none is still marked for revision
(red square). Click it to send the declaration to the regulator. You can also submit a complete declaration from the
**Progress** column of the :doc:`dashboard`.

Once submitted, the declaration is listed with the status **Under review** and its submission date, with the message
**The security objectives declaration has been submitted.** If the regulator has set one up, a confirmation email is sent.
The declaration stays **Under review** until the regulator sends the result of the review: you do not see the
regulator's results or comments before.

.. warning::

   A submitted declaration can no longer be changed or deleted: its fields are read-only.
   While it is **Under review**, you can only view it. Once the regulator has sent the result of the review,
   you can change it in a new version with **Update** (see `Update a declaration`_).

The review result
~~~~~~~~~~~~~~~~~

When the regulator has sent the result of the review, the status of the declaration on the dashboard becomes
**Passed** or **Revision required**. To see the result in detail, click the **Review** icon (pencil) of the declaration,
then **Review** in the pop-up: the declaration opens read-only.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-04.png
   :alt: Reviewed declaration with the review comment icon, the result of the objective, and the objectives needing revision in red
   :target: ../_static/images/security-objectives/fill-in-a-declaration-04.png

- The review result of the objective displayed, **Passed** or **Revision required**, appears beside **Close**.
- In the objective selector, the objectives accepted are green, and those needing revision are red squares.
- The **Review comment** icon, now marked with a blue dot, opens the regulator's comment on the declaration.
  The regulator can also comment on single measures, in the **Review comment** column.

The PDF of the declaration, downloaded from the :doc:`dashboard`, also shows the result of each objective and the
comments on the measures once the result is sent.

.. _update-a-declaration:

Update a declaration
~~~~~~~~~~~~~~~~~~~~

To answer a **Revision required**, click the **Review** icon (pencil) of the declaration on the dashboard,
then **Update** in the **Update or review security objectives statement** pop-up.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-05.png
   :alt: Update or review security objectives statement pop-up
   :target: ../_static/images/security-objectives/fill-in-a-declaration-05.png

**Update** creates a new, unsubmitted version of the declaration, which opens straight away. It keeps your answers,
your planned measures and the regulator's comments, and the objectives needing revision are still shown as red squares.
Change the answers of those objectives: as soon as you change an answer or the planned measures of an objective,
it is no longer marked for revision. Then submit the new version, which the regulator reviews again.
The earlier versions remain unchanged, and are listed under **Version control** in the **More options** menu of the dashboard.

.. note::

   **Update** is offered once the regulator has sent the result of the review, after a **Passed** as well as
   after a **Revision required**, so you can also send new information to the regulator. It is not offered while
   the declaration is **Under review**, so that the regulator does not review answers that change in the meantime.

.. _compare-versions:

Compare with the previous version
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In a declaration that has an earlier version, each measure whose switch, justification or review comment differs from
that version is outlined in orange, with a **View previous version** button. So are the **Planned Measures** when they differ.
Click the button to see the earlier answer in the **Previous version** pop-up.

.. figure:: /_static/images/security-objectives/fill-in-a-declaration-06.png
   :alt: Previous version pop-up with the earlier answer to a security measure
   :target: ../_static/images/security-objectives/fill-in-a-declaration-06.png
